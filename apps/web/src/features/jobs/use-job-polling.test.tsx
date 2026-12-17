import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  MIN_POLL_DELAY_MS,
  MAX_POLL_DELAY_MS,
  honoredRetryDelayMs,
  nextPollDelayMs,
  toJobPollingError,
  useJobPolling,
} from "./use-job-polling";
import type {
  JobPollingClient,
  JobPollingError,
  JobResultView,
  JobStatusView,
} from "./types";

const JOB_ID = `job_${"a".repeat(20)}`;
const OTHER_JOB_ID = `job_${"b".repeat(20)}`;
const SESSION_KEY = "session-synthetic-1";

function makeStatus(overrides: Partial<JobStatusView> = {}): JobStatusView {
  const now = Date.now();
  return {
    schemaVersion: "1.0.0",
    jobId: JOB_ID,
    tool: "resume_analyzer",
    status: "queued",
    progress: 0,
    phase: "queued",
    createdAt: new Date(now).toISOString(),
    updatedAt: new Date(now).toISOString(),
    expiresAt: new Date(now + 60_000).toISOString(),
    warnings: [],
    error: null,
    ...overrides,
  };
}

function makeResult(overrides: Partial<JobResultView> = {}): JobResultView {
  return {
    schemaVersion: "1.0.0",
    jobId: JOB_ID,
    tool: "resume_analyzer",
    result: { stub: true },
    warnings: [],
    usage: { inputTokens: 0, outputTokens: 0, llmCalls: 0, retries: 0, durationMs: 0 },
    ...overrides,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

class FakePollingClient implements JobPollingClient {
  readonly statusCalls: Array<{ jobId: string; at: number }> = [];
  readonly resultCalls: Array<{ jobId: string; at: number }> = [];
  readonly cancelCalls: Array<{ jobId: string; at: number }> = [];
  statusQueue: Array<() => Promise<JobStatusView>> = [];
  resultQueue: Array<() => Promise<JobResultView>> = [];
  cancelQueue: Array<() => Promise<JobStatusView>> = [];

  async getStatus(jobId: string): Promise<JobStatusView> {
    this.statusCalls.push({ jobId, at: Date.now() });
    const next = this.statusQueue.shift();
    if (next === undefined) return makeStatus({ jobId });
    return await next();
  }

  async getResult(jobId: string): Promise<JobResultView> {
    this.resultCalls.push({ jobId, at: Date.now() });
    const next = this.resultQueue.shift();
    if (next === undefined) return makeResult({ jobId });
    return await next();
  }

  async cancel(jobId: string): Promise<JobStatusView> {
    this.cancelCalls.push({ jobId, at: Date.now() });
    const next = this.cancelQueue.shift();
    if (next === undefined) return makeStatus({ jobId, status: "cancelled" });
    return await next();
  }
}

async function flush(): Promise<void> {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
}

async function advance(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
  await flush();
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-01-01T00:00:00.000Z"));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("useJobPolling bounded polling and stop conditions", () => {
  it("polls with 1s->2s->3s bounded backoff and records exact request counts", async () => {
    const initialNow = Date.now();
    const client = new FakePollingClient();
    const { result, unmount } = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client }),
    );
    await flush();
    expect(client.statusCalls).toHaveLength(1);
    expect(result.current.requestCount).toBe(1);
    expect(result.current.polling).toBe(true);

    await advance(MIN_POLL_DELAY_MS - 1);
    expect(client.statusCalls).toHaveLength(1);
    await advance(1);
    expect(client.statusCalls).toHaveLength(2);

    await advance(1_999);
    expect(client.statusCalls).toHaveLength(2);
    await advance(1);
    expect(client.statusCalls).toHaveLength(3);

    await advance(2_999);
    expect(client.statusCalls).toHaveLength(3);
    await advance(1);
    expect(client.statusCalls).toHaveLength(4);

    await advance(MAX_POLL_DELAY_MS);
    expect(client.statusCalls).toHaveLength(5);
    expect(result.current.requestCount).toBe(5);
    expect(client.statusCalls.map((call) => call.at - initialNow)).toEqual([
      0, 1_000, 3_000, 6_000, 9_000,
    ]);
    // Pure backoff helper remains bounded at 3s.
    expect([1, 2, 3, 4, 10].map(nextPollDelayMs)).toEqual([1000, 2000, 3000, 3000, 3000]);
    unmount();
  });

  it("stops on succeeded, fetches the result once, and ignores later timers", async () => {
    const client = new FakePollingClient();
    client.statusQueue = [
      () => Promise.resolve(makeStatus({ status: "running", phase: "executing", progress: 40 })),
      () => Promise.resolve(makeStatus({ status: "succeeded", phase: "completed", progress: 100 })),
    ];
    const onResult = vi.fn();
    const { result, unmount } = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client, onResult }),
    );
    await flush();
    expect(result.current.status?.status).toBe("running");
    await advance(1_000);
    expect(result.current.status?.status).toBe("succeeded");
    expect(result.current.polling).toBe(false);
    expect(result.current.result).toEqual(makeResult({ jobId: JOB_ID }));
    expect(client.statusCalls).toHaveLength(2);
    expect(client.resultCalls).toHaveLength(1);
    expect(onResult).toHaveBeenCalledTimes(1);

    await advance(30_000);
    expect(client.statusCalls).toHaveLength(2);
    expect(client.resultCalls).toHaveLength(1);
    unmount();
  });

  it.each(["failed", "cancelled", "expired"] as const)(
    "stops on terminal %s without fetching a result",
    async (terminal) => {
      const client = new FakePollingClient();
      client.statusQueue = [() =>
        Promise.resolve(makeStatus({ status: terminal, phase: terminal })),
      ];
      const { result, unmount } = renderHook(() =>
        useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client }),
      );
      await flush();
      expect(result.current.status?.status).toBe(terminal);
      expect(result.current.polling).toBe(false);
      expect(client.resultCalls).toHaveLength(0);
      await advance(10_000);
      expect(client.statusCalls).toHaveLength(1);
      unmount();
    },
  );

  it("stops at expiry without issuing an extra status request", async () => {
    const initial = Date.now();
    const client = new FakePollingClient();
    client.statusQueue = [
      () =>
        Promise.resolve(
          makeStatus({
            expiresAt: new Date(initial + 500).toISOString(),
          }),
        ),
    ];
    const { result, unmount } = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client }),
    );
    await flush();
    expect(client.statusCalls).toHaveLength(1);
    expect(result.current.expired).toBe(false);
    await advance(499);
    expect(client.statusCalls).toHaveLength(1);
    await advance(1);
    expect(result.current.expired).toBe(true);
    expect(result.current.polling).toBe(false);
    await advance(10_000);
    expect(client.statusCalls).toHaveLength(1);
    unmount();

    const alreadyExpired = new FakePollingClient();
    alreadyExpired.statusQueue = [
      () =>
        Promise.resolve(
          makeStatus({ expiresAt: new Date(Date.now() - 1).toISOString() }),
        ),
    ];
    const second = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client: alreadyExpired }),
    );
    await flush();
    expect(second.result.current.expired).toBe(true);
    expect(alreadyExpired.statusCalls).toHaveLength(1);
    second.unmount();
  });

  it("honors authoritative retry hints and falls back to bounded backoff", async () => {
    const client = new FakePollingClient();
    client.statusQueue = [
      () =>
        Promise.reject({
          data: { code: "TOO_MANY_REQUESTS", retryAfterSeconds: 5, requestId: "req_poll_1234" },
        }),
      () => Promise.resolve(makeStatus({ status: "queued" })),
    ];
    const { result, unmount } = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client }),
    );
    await flush();
    expect(client.statusCalls).toHaveLength(1);
    expect(result.current.error).toMatchObject({
      code: "TOO_MANY_REQUESTS",
      retryable: true,
      retryAfterSeconds: 5,
      message: "Too many requests. Try again shortly.",
      requestId: "req_poll_1234",
    });
    expect(result.current.polling).toBe(true);
    await advance(4_999);
    expect(client.statusCalls).toHaveLength(1);
    await advance(1);
    expect(client.statusCalls).toHaveLength(2);
    expect(result.current.error).toBeNull();
    expect(result.current.requestCount).toBe(2);
    expect(honoredRetryDelayMs(1)).toBe(1_000);
    expect(honoredRetryDelayMs(120)).toBe(60_000);
    unmount();
  });

  it("stops safely on a non-retryable error and sanitizes its error view", async () => {
    const client = new FakePollingClient();
    client.statusQueue = [
      () =>
        Promise.reject({
          data: { code: "NOT_FOUND", requestId: "req_poll_missing" },
          message: "SENTINEL_INTERNAL_DRIVER",
        }),
    ];
    const onError = vi.fn();
    const { result, unmount } = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client, onError }),
    );
    await flush();
    expect(result.current.polling).toBe(false);
    expect(result.current.error).toEqual({
      code: "NOT_FOUND",
      message: "This result is no longer available.",
      retryable: false,
      requestId: "req_poll_missing",
    });
    expect(JSON.stringify(result.current.error)).not.toContain("SENTINEL");
    expect(onError).toHaveBeenCalledTimes(1);
    await advance(10_000);
    expect(client.statusCalls).toHaveLength(1);
    expect(toJobPollingError(new Error("raw")).code).toBe("INTERNAL_SERVER_ERROR");
    unmount();
  });
});

describe("useJobPolling cancellation, identity changes, and late responses", () => {
  it("ignores a late response after unmount and does not restart polling", async () => {
    const pending = deferred<JobStatusView>();
    const client = new FakePollingClient();
    client.statusQueue = [() => pending.promise];
    const onResult = vi.fn();
    const { unmount } = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client, onResult }),
    );
    await flush();
    expect(client.statusCalls).toHaveLength(1);
    unmount();
    await act(async () => {
      pending.resolve(makeStatus({ status: "succeeded", phase: "completed" }));
      await Promise.resolve();
      await Promise.resolve();
    });
    await advance(10_000);
    expect(client.statusCalls).toHaveLength(1);
    expect(client.resultCalls).toHaveLength(0);
    expect(onResult).not.toHaveBeenCalled();
  });

  it("stops old polling and ignores late responses on session/caller change", async () => {
    const oldPending = deferred<JobStatusView>();
    const oldClient = new FakePollingClient();
    oldClient.statusQueue = [() => oldPending.promise];
    const newClient = new FakePollingClient();
    const onResult = vi.fn();
    const { result, rerender, unmount } = renderHook(
      ({ jobId, sessionKey, client }) =>
        useJobPolling({ jobId, sessionKey, client, onResult }),
      {
        initialProps: {
          jobId: JOB_ID,
          sessionKey: SESSION_KEY,
          client: oldClient as JobPollingClient,
        },
      },
    );
    await flush();
    expect(oldClient.statusCalls).toHaveLength(1);

    rerender({ jobId: OTHER_JOB_ID, sessionKey: "session-synthetic-2", client: newClient });
    await flush();
    expect(newClient.statusCalls).toHaveLength(1);
    expect(result.current.status?.jobId).toBe(OTHER_JOB_ID);
    expect(result.current.requestCount).toBe(1);

    await act(async () => {
      oldPending.resolve(makeStatus({ jobId: JOB_ID, status: "succeeded", phase: "completed" }));
      await Promise.resolve();
      await Promise.resolve();
    });
    await advance(10_000);
    expect(oldClient.statusCalls).toHaveLength(1);
    expect(oldClient.resultCalls).toHaveLength(0);
    expect(onResult).not.toHaveBeenCalled();
    expect(result.current.status?.jobId).toBe(OTHER_JOB_ID);

    // Caller/client replacement also fences the old generation.
    const pending = deferred<JobStatusView>();
    const replacement = new FakePollingClient();
    replacement.statusQueue = [() => pending.promise];
    rerender({ jobId: OTHER_JOB_ID, sessionKey: "session-synthetic-2", client: replacement });
    await flush();
    expect(replacement.statusCalls).toHaveLength(1);
    replacement.statusQueue = [];
    const finalClient = new FakePollingClient();
    rerender({ jobId: OTHER_JOB_ID, sessionKey: "session-synthetic-2", client: finalClient });
    await flush();
    await act(async () => {
      pending.resolve(makeStatus({ jobId: OTHER_JOB_ID, status: "failed", phase: "failed" }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(result.current.status?.status).not.toBe("failed");
    expect(finalClient.statusCalls).toHaveLength(1);
    unmount();
  });

  it("stops on session identity change to null and supports stop()", async () => {
    const client = new FakePollingClient();
    const { result, rerender, unmount } = renderHook(
      ({ sessionKey }: { sessionKey: string | null }) =>
        useJobPolling({ jobId: JOB_ID, sessionKey, client }),
      { initialProps: { sessionKey: SESSION_KEY as string | null } },
    );
    await flush();
    expect(client.statusCalls).toHaveLength(1);
    rerender({ sessionKey: null });
    await flush();
    expect(result.current.polling).toBe(false);
    await advance(10_000);
    expect(client.statusCalls).toHaveLength(1);

    rerender({ sessionKey: SESSION_KEY });
    await flush();
    expect(client.statusCalls).toHaveLength(2);
    act(() => {
      result.current.stop();
    });
    expect(result.current.polling).toBe(false);
    await advance(10_000);
    expect(client.statusCalls).toHaveLength(2);
    unmount();
  });

  it("cancels a running job, continues polling until terminal, and fetches the result on a race win", async () => {
    const client = new FakePollingClient();
    client.statusQueue = [
      () => Promise.resolve(makeStatus({ status: "running", phase: "executing", progress: 40 })),
      () => Promise.resolve(makeStatus({ status: "cancelled", phase: "cancelled" })),
    ];
    client.cancelQueue = [
      () =>
        Promise.resolve(
          makeStatus({ status: "running", phase: "cancelling", progress: 40 }),
        ),
    ];
    const { result, unmount } = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client }),
    );
    await flush();
    expect(result.current.status?.status).toBe("running");
    let cancelPromise: Promise<void> | null = null;
    await act(async () => {
      cancelPromise = result.current.cancel();
      await cancelPromise;
    });
    expect(client.cancelCalls).toHaveLength(1);
    expect(result.current.status?.phase).toBe("cancelling");
    expect(result.current.polling).toBe(true);
    await advance(1_000);
    expect(result.current.status?.status).toBe("cancelled");
    expect(result.current.polling).toBe(false);
    await advance(10_000);
    expect(client.statusCalls).toHaveLength(2);
    expect(client.resultCalls).toHaveLength(0);
    unmount();

    const raceClient = new FakePollingClient();
    raceClient.statusQueue = [
      () => Promise.resolve(makeStatus({ status: "running", phase: "executing", progress: 50 })),
    ];
    raceClient.cancelQueue = [
      () => Promise.resolve(makeStatus({ status: "succeeded", phase: "completed", progress: 100 })),
    ];
    const race = renderHook(() =>
      useJobPolling({ jobId: JOB_ID, sessionKey: SESSION_KEY, client: raceClient }),
    );
    await flush();
    await act(async () => {
      await race.result.current.cancel();
    });
    expect(race.result.current.status?.status).toBe("succeeded");
    expect(race.result.current.result?.result).toEqual({ stub: true });
    expect(raceClient.resultCalls).toHaveLength(1);
    await advance(10_000);
    expect(raceClient.statusCalls).toHaveLength(1);
    race.unmount();
  });

  it("supports error views without echoing untrusted raw error text", () => {
    const view: JobPollingError = toJobPollingError({
      shape: {
        data: {
          code: "SERVICE_UNAVAILABLE",
          retryAfterSeconds: 3,
          requestId: "req_shape_1234",
        },
      },
      cause: { retryAfterSeconds: 9 },
      message: "SENTINEL_DRIVER_TEXT",
    });
    expect(view).toEqual({
      code: "SERVICE_UNAVAILABLE",
      message: "The service is temporarily unavailable.",
      retryable: true,
      requestId: "req_shape_1234",
      retryAfterSeconds: 3,
    });
  });
});
