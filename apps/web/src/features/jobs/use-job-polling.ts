"use client";

/**
 * Deterministic client polling hook for public job status/result/cancel (T-025).
 * Status polling is bounded to a 1s->3s backoff, honors server Retry-After
 * hints, and stops on terminal/expired state, manual stop, unmount, or any
 * job/session/client identity change. Every in-flight response is fenced by a
 * generation token so a late response cannot restore state or reschedule work.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  isTerminalJobState,
  type JobPollingClient,
  type JobPollingError,
  type JobPollingScheduler,
  type JobResultView,
  type JobStatusView,
} from "./types";

export const MIN_POLL_DELAY_MS = 1_000;
export const MAX_POLL_DELAY_MS = 3_000;
export const MAX_RETRY_HINT_DELAY_MS = 60_000;
const DEFAULT_RETRY_AFTER_SECONDS = 1;

const defaultScheduler: JobPollingScheduler = {
  setTimeout(callback, ms) {
    return globalThis.setTimeout(callback, ms);
  },
  clearTimeout(handle) {
    globalThis.clearTimeout(handle as ReturnType<typeof globalThis.setTimeout>);
  },
  now() {
    return Date.now();
  },
};

export interface UseJobPollingOptions {
  jobId: string | null;
  /** Opaque caller/session identity; changing it stops old polling and resets state. */
  sessionKey: string | number | null;
  client: JobPollingClient;
  onResult?: (result: JobResultView) => void;
  onError?: (error: JobPollingError) => void;
  /** Injectable timer/clock seam for deterministic fake-clock tests. */
  scheduler?: JobPollingScheduler;
}

export interface UseJobPollingResult {
  status: JobStatusView | null;
  result: JobResultView | null;
  error: JobPollingError | null;
  polling: boolean;
  expired: boolean;
  cancelling: boolean;
  /** Number of status requests initiated by the current polling generation. */
  requestCount: number;
  cancel(): Promise<void>;
  stop(): void;
}

interface PollingState {
  generation: number;
  client: JobPollingClient;
  jobId: string | null;
  sessionKey: string | number | null;
  status: JobStatusView | null;
  result: JobResultView | null;
  error: JobPollingError | null;
  polling: boolean;
  expired: boolean;
  cancelling: boolean;
  requestCount: number;
}

const SAFE_POLLING_MESSAGES: Record<string, string> = {
  BAD_REQUEST: "Check the highlighted fields.",
  PAYLOAD_TOO_LARGE: "This document is too large.",
  UNAUTHORIZED: "Your session expired. Start again.",
  FORBIDDEN: "Request was rejected.",
  NOT_FOUND: "This result is no longer available.",
  TOO_MANY_REQUESTS: "Too many requests. Try again shortly.",
  TIMEOUT: "The request took too long.",
  CONFLICT: "The request conflicts with the current job state.",
  PRECONDITION_FAILED: "The request could not be completed yet.",
  SERVICE_UNAVAILABLE: "The service is temporarily unavailable.",
  INTERNAL_SERVER_ERROR: "Something went wrong.",
};

const RETRYABLE_CODES = new Set([
  "TOO_MANY_REQUESTS",
  "SERVICE_UNAVAILABLE",
  "TIMEOUT",
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function validCode(value: unknown): string | undefined {
  return typeof value === "string" && /^[A-Z_]+$/.test(value) ? value : undefined;
}

function validRetry(value: unknown): number | undefined {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 1) return undefined;
  return Math.min(3600, Math.max(1, Math.floor(value)));
}

/** Convert tRPC/client failures into a fixed, value-free error view. */
export function toJobPollingError(error: unknown): JobPollingError {
  const root = isRecord(error) ? error : {};
  const shape = isRecord(root.shape) ? root.shape : undefined;
  const data =
    (isRecord(root.data) ? root.data : undefined) ??
    (shape !== undefined && isRecord(shape.data) ? shape.data : undefined) ??
    {};
  const cause = isRecord(root.cause) ? root.cause : undefined;
  const code =
    validCode(data.code) ??
    validCode(root.code) ??
    "INTERNAL_SERVER_ERROR";
  const retryAfterSeconds =
    validRetry(data.retryAfterSeconds) ??
    validRetry(cause?.retryAfterSeconds) ??
    validRetry(root.retryAfterSeconds);
  const requestId =
    typeof data.requestId === "string" && /^[A-Za-z0-9_-]{8,64}$/.test(data.requestId)
      ? data.requestId
      : undefined;
  return {
    code,
    message: SAFE_POLLING_MESSAGES[code] ?? "The request could not be completed.",
    retryable: RETRYABLE_CODES.has(code) || retryAfterSeconds !== undefined,
    ...(requestId === undefined ? {} : { requestId }),
    ...(retryAfterSeconds === undefined ? {} : { retryAfterSeconds }),
  };
}

export function nextPollDelayMs(attempt: number): number {
  const exponent = Math.max(0, Math.min(attempt - 1, 2));
  return Math.min(MAX_POLL_DELAY_MS, MIN_POLL_DELAY_MS * 2 ** exponent);
}

export function honoredRetryDelayMs(retryAfterSeconds: number): number {
  const seconds = Number.isFinite(retryAfterSeconds)
    ? Math.floor(retryAfterSeconds)
    : DEFAULT_RETRY_AFTER_SECONDS;
  return Math.min(
    MAX_RETRY_HINT_DELAY_MS,
    Math.max(MIN_POLL_DELAY_MS, seconds * 1_000),
  );
}

function isExpired(status: JobStatusView, nowMs: number): boolean {
  if (status.expiresAt === null) return false;
  const expiry = Date.parse(status.expiresAt);
  return Number.isFinite(expiry) && expiry <= nowMs;
}

export function useJobPolling(options: UseJobPollingOptions): UseJobPollingResult {
  const { jobId, sessionKey, client } = options;
  const scheduler = options.scheduler ?? defaultScheduler;

  const [state, setState] = useState<PollingState>(() => ({
    generation: 0,
    client,
    jobId,
    sessionKey,
    status: null,
    result: null,
    error: null,
    polling: false,
    expired: false,
    cancelling: false,
    requestCount: 0,
  }));

  const generationRef = useRef(0);
  const timerRef = useRef<unknown>(null);
  const activeJobRef = useRef<string | null>(null);
  const clientRef = useRef(client);
  const schedulerRef = useRef(scheduler);
  const onResultRef = useRef(options.onResult);
  const onErrorRef = useRef(options.onError);
  const fetchResultRef = useRef<((generation: number, id: string) => Promise<void>) | null>(null);
  const clearTimerRef = useRef<() => void>(() => {});

  useEffect(() => {
    clientRef.current = client;
    schedulerRef.current = scheduler;
    onResultRef.current = options.onResult;
    onErrorRef.current = options.onError;
  }, [client, scheduler, options.onResult, options.onError]);

  useEffect(() => {
    const generation = ++generationRef.current;
    const timerApi = schedulerRef.current;
    let disposed = false;
    let attempts = 0;
    let expiresAtMs: number | null = null;

    const isCurrent = (): boolean =>
      !disposed && generationRef.current === generation;

    const clearTimer = (): void => {
      if (timerRef.current !== null) {
        timerApi.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
    clearTimerRef.current = clearTimer;
    activeJobRef.current = jobId;

    const applyFor = (
      forGeneration: number,
      update: (current: PollingState) => PollingState,
    ): void => {
      setState((previous) => {
        const base =
          previous.generation === forGeneration &&
          previous.client === client &&
          previous.jobId === jobId &&
          previous.sessionKey === sessionKey
            ? previous
            : {
                generation: forGeneration,
                client,
                jobId,
                sessionKey,
                status: null,
                result: null,
                error: null,
                polling: false,
                expired: false,
                cancelling: false,
                requestCount: 0,
              };
        return update(base);
      });
    };
    const apply = (update: (current: PollingState) => PollingState): void => {
      applyFor(generation, update);
    };

    if (jobId === null || sessionKey === null || sessionKey === undefined) {
      fetchResultRef.current = null;
      return () => {
        disposed = true;
        clearTimer();
      };
    }

    const expireNow = (): void => {
      apply((current) => ({ ...current, expired: true, polling: false }));
      clearTimer();
    };

    const schedule = (delayMs: number): void => {
      if (!isCurrent()) return;
      let effective = delayMs;
      if (expiresAtMs !== null) {
        const remaining = expiresAtMs - timerApi.now();
        if (remaining <= 0) {
          expireNow();
          return;
        }
        effective = Math.min(effective, remaining);
      }
      clearTimer();
      timerRef.current = timerApi.setTimeout(() => {
        timerRef.current = null;
        if (!isCurrent()) return;
        if (expiresAtMs !== null && timerApi.now() >= expiresAtMs) {
          expireNow();
          return;
        }
        void pollOnce();
      }, effective);
    };

    const loadResult = async (forGeneration: number, id: string): Promise<void> => {
      if (forGeneration !== generationRef.current) return;
      try {
        const fetched = await client.getResult(id);
        if (forGeneration !== generationRef.current) return;
        applyFor(forGeneration, (current) => ({ ...current, result: fetched }));
        onResultRef.current?.(fetched);
      } catch (caught) {
        if (forGeneration !== generationRef.current) return;
        const view = toJobPollingError(caught);
        applyFor(forGeneration, (current) => ({ ...current, error: view }));
        onErrorRef.current?.(view);
      }
    };
    fetchResultRef.current = loadResult;

    const pollOnce = async (): Promise<void> => {
      if (!isCurrent()) return;
      apply((current) => ({
        ...current,
        polling: true,
        requestCount: current.requestCount + 1,
      }));
      try {
        const next = await client.getStatus(jobId);
        if (!isCurrent()) return;
        apply((current) => ({ ...current, status: next, error: null }));
        if (next.expiresAt !== null) {
          const parsed = Date.parse(next.expiresAt);
          expiresAtMs = Number.isFinite(parsed) ? parsed : null;
        } else {
          expiresAtMs = null;
        }
        if (isExpired(next, timerApi.now())) {
          expireNow();
          return;
        }
        if (isTerminalJobState(next.status)) {
          apply((current) => ({ ...current, polling: false }));
          clearTimer();
          if (next.status === "succeeded") {
            await loadResult(generation, jobId);
          }
          return;
        }
        attempts += 1;
        schedule(nextPollDelayMs(attempts));
      } catch (caught) {
        if (!isCurrent()) return;
        const view = toJobPollingError(caught);
        apply((current) => ({ ...current, error: view }));
        onErrorRef.current?.(view);
        if (view.retryable) {
          if (view.retryAfterSeconds !== undefined) {
            schedule(honoredRetryDelayMs(view.retryAfterSeconds));
          } else {
            attempts += 1;
            schedule(nextPollDelayMs(attempts));
          }
        } else {
          apply((current) => ({ ...current, polling: false }));
          clearTimer();
        }
      }
    };

    void pollOnce();

    return () => {
      disposed = true;
      clearTimer();
    };
  }, [jobId, sessionKey, client]);

  const stop = useCallback(() => {
    const nextGeneration = generationRef.current + 1;
    generationRef.current = nextGeneration;
    clearTimerRef.current();
    activeJobRef.current = null;
    fetchResultRef.current = null;
    setState((previous) => ({
      ...previous,
      generation: nextGeneration,
      polling: false,
    }));
  }, []);

  const cancel = useCallback(async () => {
    const id = activeJobRef.current;
    if (id === null) return;
    const generation = generationRef.current;
    setState((previous) => ({ ...previous, cancelling: true }));
    try {
      const next = await clientRef.current.cancel(id);
      if (generation !== generationRef.current || activeJobRef.current !== id) return;
      if (isExpired(next, schedulerRef.current.now())) {
        const nextGeneration = generationRef.current + 1;
        generationRef.current = nextGeneration;
        clearTimerRef.current();
        setState((previous) => ({
          ...previous,
          generation: nextGeneration,
          status: next,
          error: null,
          expired: true,
          polling: false,
        }));
        return;
      }
      if (isTerminalJobState(next.status)) {
        const nextGeneration = generationRef.current + 1;
        generationRef.current = nextGeneration;
        clearTimerRef.current();
        setState((previous) => ({
          ...previous,
          generation: nextGeneration,
          status: next,
          error: null,
          polling: false,
        }));
        if (next.status === "succeeded") {
          await fetchResultRef.current?.(nextGeneration, id);
        }
      } else {
        setState((previous) => ({ ...previous, status: next, error: null }));
      }
    } catch (caught) {
      if (generation !== generationRef.current || activeJobRef.current !== id) return;
      const view = toJobPollingError(caught);
      setState((previous) => ({ ...previous, error: view }));
      onErrorRef.current?.(view);
    } finally {
      if (activeJobRef.current === id) {
        setState((previous) => ({ ...previous, cancelling: false }));
      }
    }
  }, []);

  useEffect(
    () => () => {
      generationRef.current += 1;
      clearTimerRef.current();
      activeJobRef.current = null;
      fetchResultRef.current = null;
    },
    [],
  );

  const current =
    state.client === client &&
    state.jobId === jobId &&
    state.sessionKey === sessionKey
      ? state
      : {
          status: null,
          result: null,
          error: null,
          polling: false,
          expired: false,
          cancelling: false,
          requestCount: 0,
        };

  return {
    status: current.status,
    result: current.result,
    error: current.error,
    polling: current.polling,
    expired: current.expired,
    cancelling: current.cancelling,
    requestCount: current.requestCount,
    cancel,
    stop,
  };
}
