import { describe, expect, it } from "vitest";
import type { TRPCError } from "@trpc/server";
import { InternalAiError } from "@/server/ai/client";
import type { JobCreated, JobResult, JobStatus, JobSubmitRequest } from "@/server/ai/contracts";
import { parseServerEnv } from "@/server/config/env";
import { deriveIpBucket, getProcessLocalKey, UNKNOWN_GROUP } from "@/server/rate-limit/ip";
import { StagingUnavailableError } from "@/server/rate-limit/errors";
import { MemoryRateLimitStore } from "@/server/rate-limit/limiter";
import { utcDayStart } from "@/server/rate-limit/service";
import {
  MemoryStagingStore,
  type StageWrite,
  type StagingPurgeResult,
  type StagingStore,
} from "@/server/rate-limit/staging";
import { deriveSessionBinding, signSessionId, verifySignedCookie } from "@/server/session/crypto";
import { createSessionId } from "@/server/session/id";
import { MemorySessionStore } from "@/server/session/store";
import {
  SessionStoreUnavailableError,
  type Clock,
  type SessionPurgeClient,
  type SessionStore,
} from "@/server/session/types";
import { createServerCaller } from "@/server/trpc/caller";
import type { ContextInput } from "@/server/trpc/init";
import { hashJobInput } from "./input";
import type { JobControlClient } from "./types";

const COOKIE_SECRET = "synthetic-cookie-secret-0123456789abcdef";
const HMAC_SECRET = "synthetic-internal-hmac-secret-0123456789";
const ORIGIN = "http://127.0.0.1:3000";
const NOW_SECONDS = 1_700_000_000;
const NOW_MS = NOW_SECONDS * 1_000;
const ISO_CREATED = new Date(NOW_MS).toISOString();
const ISO_UPDATED = new Date(NOW_MS + 1_000).toISOString();
const ISO_EXPIRES = new Date(NOW_MS + 1_800_000).toISOString();
const INPUT_SENTINEL = "SYNTHETIC_INPUT_SENTINEL_T025";
const ERROR_SENTINEL = "SYNTHETIC_DRIVER_ERROR_T025";

class FakeClock implements Clock {
  constructor(public seconds = NOW_SECONDS) {}
  now(): number {
    return this.seconds;
  }
  advance(seconds: number): void {
    this.seconds += seconds;
  }
}

class SpyStagingStore implements StagingStore {
  readonly inner: MemoryStagingStore;
  stageCalls = 0;
  invalidateCalls = 0;

  constructor(clock: Clock) {
    this.inner = new MemoryStagingStore(clock);
  }

  startSession(sid: string): void {
    this.inner.startSession(sid);
  }

  descriptorForTest(handle: string) {
    return this.inner.descriptorForTest(handle);
  }

  async stage(write: StageWrite) {
    this.stageCalls += 1;
    return await this.inner.stage(write);
  }

  async invalidate(
    indexKey: string,
    maxKeys: number,
    maxIterations: number,
  ): Promise<StagingPurgeResult> {
    this.invalidateCalls += 1;
    return await this.inner.invalidate(indexKey, maxKeys, maxIterations);
  }
}

class FailingSessionStore implements SessionStore {
  async get(): Promise<never> {
    throw new SessionStoreUnavailableError();
  }
  async create(): Promise<never> {
    throw new SessionStoreUnavailableError();
  }
  async refresh(): Promise<never> {
    throw new SessionStoreUnavailableError();
  }
  async delete(): Promise<never> {
    throw new SessionStoreUnavailableError();
  }
}

interface FakeJobEntry {
  binding: string;
  status: JobStatus;
  result: JobResult | null;
}

class FakeJobControlClient implements JobControlClient {
  readonly activeCap: number;
  readonly rateLimitRetry: number;
  readonly jobs = new Map<string, FakeJobEntry>();
  readonly byKey = new Map<string, { digest: string; tool: string; jobId: string }>();
  readonly activeJobs = new Set<string>();
  readonly statusRequestIds: string[] = [];
  readonly submitRequestIds: string[] = [];
  readonly cancelRequestIds: string[] = [];
  readonly resultRequestIds: string[] = [];
  charges = 0;
  submitCalls = 0;
  statusCalls = 0;
  resultCalls = 0;
  cancelCalls = 0;
  lastSubmit: { input: JobSubmitRequest; requestId?: string } | null = null;
  submitError: Error | null = null;
  statusError: Error | null = null;
  resultError: Error | null = null;
  cancelError: Error | null = null;
  failStatusReads = 0;
  statusTransform: ((status: JobStatus) => JobStatus) | null = null;
  private sequence = 0;
  private submitLock: Promise<void> = Promise.resolve();

  constructor(options: { activeCap?: number; rateLimitRetry?: number } = {}) {
    this.activeCap = options.activeCap ?? 1;
    this.rateLimitRetry = options.rateLimitRetry ?? 7;
  }

  private clone<T>(value: T): T {
    return JSON.parse(JSON.stringify(value)) as T;
  }

  private created(entry: FakeJobEntry): JobCreated {
    return {
      schemaVersion: "1.0.0",
      jobId: entry.status.jobId,
      state: entry.status.state,
      createdAt: entry.status.createdAt,
    };
  }

  async submitJob(
    input: JobSubmitRequest,
    options?: { requestId?: string },
  ): Promise<JobCreated> {
    this.submitCalls += 1;
    this.lastSubmit = { input: this.clone(input), requestId: options?.requestId };
    if (options?.requestId !== undefined) this.submitRequestIds.push(options.requestId);
    await Promise.resolve();
    const previous = this.submitLock;
    let release!: () => void;
    this.submitLock = new Promise<void>((resolve) => {
      release = resolve;
    });
    await previous;
    try {
      if (this.submitError !== null) throw this.submitError;
      const key = `${input.sessionBinding}:${input.idempotencyKey}`;
      const existing = this.byKey.get(key);
      if (existing !== undefined) {
        if (existing.digest !== input.digest || existing.tool !== input.tool) {
          throw new InternalAiError("E_INPUT_INVALID", 400);
        }
        return this.created(this.jobs.get(existing.jobId)!);
      }
      if (this.activeJobs.size >= this.activeCap) {
        throw new InternalAiError("E_RATE_LIMITED", 429, this.rateLimitRetry);
      }
      this.sequence += 1;
      const jobId = `job_${String(this.sequence).padStart(20, "0")}`;
      const status: JobStatus = {
        schemaVersion: "1.0.0",
        jobId,
        tool: input.tool,
        state: "queued",
        progress: 0,
        phase: "queued",
        createdAt: ISO_CREATED,
        updatedAt: ISO_UPDATED,
        expiresAt: ISO_EXPIRES,
        error: null,
        warnings: [],
      };
      const entry: FakeJobEntry = { binding: input.sessionBinding, status, result: null };
      this.jobs.set(jobId, entry);
      this.byKey.set(key, { digest: input.digest, tool: input.tool, jobId });
      this.activeJobs.add(jobId);
      this.charges += 1;
      return this.created(entry);
    } finally {
      release();
    }
  }

  private lookup(binding: string, jobId: string): FakeJobEntry {
    const entry = this.jobs.get(jobId);
    if (entry === undefined || entry.binding !== binding) {
      throw new InternalAiError("E_NOT_FOUND", 404);
    }
    return entry;
  }

  async getJobStatus(
    binding: string,
    jobId: string,
    options?: { requestId?: string },
  ): Promise<JobStatus> {
    this.statusCalls += 1;
    if (options?.requestId !== undefined) this.statusRequestIds.push(options.requestId);
    if (this.statusError !== null) throw this.statusError;
    if (this.failStatusReads > 0) {
      this.failStatusReads -= 1;
      throw new InternalAiError("E_UNAVAILABLE", 503);
    }
    const entry = this.lookup(binding, jobId);
    const status = this.clone(entry.status);
    return this.statusTransform === null ? status : this.statusTransform(status);
  }

  async getJobResult(
    binding: string,
    jobId: string,
    options?: { requestId?: string },
  ): Promise<JobResult> {
    this.resultCalls += 1;
    if (options?.requestId !== undefined) this.resultRequestIds.push(options.requestId);
    if (this.resultError !== null) throw this.resultError;
    const entry = this.lookup(binding, jobId);
    if (entry.status.state !== "succeeded" || entry.result === null) {
      throw new InternalAiError("E_NOT_FOUND", 404);
    }
    return this.clone(entry.result);
  }

  async cancelJob(
    binding: string,
    jobId: string,
    options?: { requestId?: string },
  ): Promise<JobStatus> {
    this.cancelCalls += 1;
    if (options?.requestId !== undefined) this.cancelRequestIds.push(options.requestId);
    if (this.cancelError !== null) throw this.cancelError;
    const entry = this.lookup(binding, jobId);
    if (["succeeded", "failed", "cancelled", "expired"].includes(entry.status.state)) {
      return this.clone(entry.status);
    }
    if (entry.status.state === "queued") {
      entry.status = {
        ...entry.status,
        state: "cancelled",
        phase: "cancelled",
        progress: 0,
        updatedAt: ISO_UPDATED,
        error: { code: "E_CANCELLED", message: "Cancelled." },
      };
      this.activeJobs.delete(jobId);
    } else {
      entry.status = { ...entry.status, phase: "cancelling", updatedAt: ISO_UPDATED };
    }
    return this.clone(entry.status);
  }

  setState(
    jobId: string,
    state: JobStatus["state"],
    overrides: Partial<JobStatus> = {},
  ): void {
    const entry = this.jobs.get(jobId);
    if (entry === undefined) throw new Error("missing fake job");
    entry.status = { ...entry.status, state, ...overrides };
    if (["succeeded", "failed", "cancelled", "expired"].includes(state)) {
      this.activeJobs.delete(jobId);
    }
  }

  markSucceeded(jobId: string, resultValue: Record<string, unknown> = { stub: true }): void {
    const entry = this.jobs.get(jobId);
    if (entry === undefined) throw new Error("missing fake job");
    this.setState(jobId, "succeeded", { phase: "completed", progress: 100, error: null });
    entry.result = {
      schemaVersion: "1.0.0",
      jobId,
      tool: entry.status.tool as JobResult["tool"],
      result: resultValue,
      warnings: [],
      usage: {
        inputTokens: 0,
        outputTokens: 0,
        llmCalls: 0,
        retries: 0,
        durationMs: 0,
      },
    };
  }
}

function makeEnv(overrides: Record<string, string> = {}) {
  return parseServerEnv({
    APPLYSMART_APP_ENV: "development",
    APPLYSMART_PUBLIC_ORIGIN: ORIGIN,
    APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
    APPLYSMART_SESSION_COOKIE_SECRET: COOKIE_SECRET,
    APPLYSMART_INTERNAL_HMAC_SECRET: HMAC_SECRET,
    APPLYSMART_RATE_LIMIT_IP_REQUESTS: "1000",
    APPLYSMART_RATE_LIMIT_IP_WINDOW: "60s",
    APPLYSMART_RATE_LIMIT_SESSION_DAILY: "20",
    APPLYSMART_RATE_LIMIT_IP_DAILY: "100",
    APPLYSMART_RATE_LIMIT_GLOBAL_DAILY: "1000",
    APPLYSMART_RATE_LIMIT_SESSION_ACTIVE: "1",
    ...overrides,
  });
}

interface HarnessOptions {
  envOverrides?: Record<string, string>;
  ingress?: ContextInput["ingress"];
  client?: FakeJobControlClient;
  store?: SessionStore;
  stagingStore?: StagingStore;
  headers?: Headers;
  rateLimitStore?: MemoryRateLimitStore;
}

async function makeHarness(options: HarnessOptions = {}) {
  const clock = new FakeClock();
  const env = makeEnv(options.envOverrides);
  const store = options.store ?? new MemorySessionStore(clock);
  const stagingStore = options.stagingStore ?? new SpyStagingStore(clock);
  const rateLimitStore = options.rateLimitStore ?? new MemoryRateLimitStore(clock);
  const client = options.client ?? new FakeJobControlClient();
  const headers =
    options.headers ??
    new Headers({
      "sec-fetch-site": "same-origin",
      "x-request-id": "req_t025_test_001",
    });
  const responseHeaders = new Headers();
  const purge: SessionPurgeClient = { async purgeSessionBinding() {} };
  const caller = await createServerCaller({
    headers,
    responseHeaders,
    env,
    clock,
    store,
    stagingStore,
    jobClient: client,
    rateLimitStore,
    purge,
    ...(options.ingress === undefined ? {} : { ingress: options.ingress }),
  });

  async function seedSession(absoluteExpiry?: number): Promise<{ sid: string; cookie: string }> {
    const sid = createSessionId();
    const now = clock.now();
    await store.create(
      sid,
      { created: now, lastSeen: now, absoluteExpiry: absoluteExpiry ?? now + 3600 },
      3600,
    );
    if (stagingStore instanceof SpyStagingStore) stagingStore.startSession(sid);
    const cookie = signSessionId(sid, COOKIE_SECRET);
    headers.set("cookie", `applysmart_session=${cookie}`);
    if (store instanceof MemorySessionStore) store.writes.length = 0;
    return { sid, cookie };
  }

  return {
    caller,
    clock,
    env,
    store,
    stagingStore,
    rateLimitStore,
    client,
    headers,
    responseHeaders,
    seedSession,
  };
}

async function failureOf(promise: Promise<unknown>): Promise<TRPCError> {
  try {
    await promise;
  } catch (error) {
    return error as TRPCError;
  }
  throw new Error("expected failure");
}

function retryOf(error: unknown): number | undefined {
  const shape = error as {
    cause?: { retryAfterSeconds?: number };
    data?: { retryAfterSeconds?: number };
  };
  return shape.data?.retryAfterSeconds ?? shape.cause?.retryAfterSeconds;
}

function createInput(
  text = INPUT_SENTINEL,
  idempotencyKey = "synthetic_job_key_001",
  tool: "resume_analyzer" | "jd_analyzer" = "resume_analyzer",
) {
  return { tool, input: { text }, idempotencyKey };
}

describe("public job.create staging, idempotency, and public shape", () => {
  it("stages D-046 rules and hashes exact input, returning only approved public fields", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 4 }),
      envOverrides: {
        APPLYSMART_RATE_LIMIT_SESSION_DAILY: "2",
        APPLYSMART_RATE_LIMIT_IP_DAILY: "3",
        APPLYSMART_RATE_LIMIT_GLOBAL_DAILY: "10",
      },
    });
    const { sid } = await harness.seedSession();
    const input = createInput(INPUT_SENTINEL, "synthetic_job_key_001");
    const created = await harness.caller.job.create(input);

    expect(Object.keys(created).sort()).toEqual(["expiresAt", "jobId", "status"]);
    expect(created.jobId).toMatch(/^job_[A-Za-z0-9_-]{16,54}$/);
    expect(created.status).toBe("queued");
    expect(created.expiresAt).toBe(ISO_EXPIRES);
    const serialized = JSON.stringify(created);
    expect(serialized).not.toContain(INPUT_SENTINEL);
    expect(serialized).not.toContain("hdl_");

    expect(harness.client.charges).toBe(1);
    expect(harness.client.submitCalls).toBe(1);
    expect(harness.client.statusCalls).toBe(1);
    expect(harness.client.submitRequestIds).toEqual(["req_t025_test_001"]);
    expect(harness.client.statusRequestIds).toEqual(["req_t025_test_001"]);
    const submit = harness.client.lastSubmit!;
    const expectedBinding = deriveSessionBinding(sid, HMAC_SECRET);
    expect(submit.input).toMatchObject({
      schemaVersion: "1.0.0",
      sessionBinding: expectedBinding,
      idempotencyKey: input.idempotencyKey,
      digest: hashJobInput(input.tool, input.input),
      tool: input.tool,
    });
    expect(submit.input.handle).toMatch(/^hdl_[0-9a-f]{64}$/);

    const descriptor = (harness.stagingStore as SpyStagingStore).descriptorForTest(
      submit.input.handle,
    );
    expect(descriptor).not.toBeNull();
    const windowStart = utcDayStart(harness.clock.now());
    const ipBucket = deriveIpBucket(getProcessLocalKey(), UNKNOWN_GROUP, windowStart);
    expect(descriptor).toMatchObject({
      binding: expectedBinding,
      digest: hashJobInput(input.tool, input.input),
      idempotencyKey: input.idempotencyKey,
      tool: input.tool,
      windowStart,
      windowEnd: windowStart + 86_400,
    });
    expect(descriptor!.rules).toEqual([
      { key: `rl:session-daily:${expectedBinding}:${windowStart}`, limit: 2 },
      { key: `rl:ip-daily:${ipBucket}:${windowStart}`, limit: 3 },
      { key: `rl:global-daily:${"0".repeat(64)}:${windowStart}`, limit: 10 },
    ]);
  });

  it("rejects invalid, unsupported, and oversize input before staging", async () => {
    const harness = await makeHarness();
    await harness.seedSession();
    const staging = harness.stagingStore as SpyStagingStore;
    const invalidInputs: unknown[] = [
      { ...createInput(), input: { text: INPUT_SENTINEL, extra: "unsupported" } },
      { ...createInput(), extraTopLevel: "unsupported" },
      { ...createInput(), tool: "other_tool" },
      { ...createInput(), idempotencyKey: "short" },
      { ...createInput(), input: { text: "   " } },
      { ...createInput(), input: { text: "x".repeat(200_001) } },
    ];
    for (const invalid of invalidInputs) {
      const error = await failureOf(harness.caller.job.create(invalid as never));
      expect(error.code).toBe("BAD_REQUEST");
      expect(JSON.stringify(error)).not.toContain(INPUT_SENTINEL);
      expect(JSON.stringify(error)).not.toContain("unsupported");
    }
    expect(staging.stageCalls).toBe(0);
    expect(harness.client.submitCalls).toBe(0);
    expect(harness.client.charges).toBe(0);
    expect((harness.store as MemorySessionStore).writes).toEqual([]);
  });

  it("requires an active signed session and returns uniform safe unauthorized errors", async () => {
    const harness = await makeHarness();
    const staging = harness.stagingStore as SpyStagingStore;
    const noCookie = await failureOf(harness.caller.job.create(createInput()));
    expect(noCookie.code).toBe("UNAUTHORIZED");
    expect(noCookie.message).toBe("Your session expired. Start again.");

    harness.headers.set("cookie", "applysmart_session=forged.invalid");
    const forged = await failureOf(harness.caller.job.create(createInput()));
    expect(forged.code).toBe("UNAUTHORIZED");

    harness.headers.delete("cookie");
    for (const operation of [
      harness.caller.job.status({ jobId: `job_${"a".repeat(20)}` }),
      harness.caller.job.result({ jobId: `job_${"a".repeat(20)}` }),
      harness.caller.job.cancel({ jobId: `job_${"a".repeat(20)}` }),
    ]) {
      const error = await failureOf(operation);
      expect(error.code).toBe("UNAUTHORIZED");
      expect(error.message).toBe("Your session expired. Start again.");
    }

    await harness.seedSession(harness.clock.now() - 1);
    const expired = await failureOf(harness.caller.job.create(createInput()));
    expect(expired.code).toBe("UNAUTHORIZED");
    expect(expired.message).toBe("Your session expired. Start again.");
    expect(staging.stageCalls).toBe(0);
    expect(harness.client.submitCalls).toBe(0);
    expect((harness.store as MemorySessionStore).writes).toEqual([]);
  });

  it("returns the same job for exact retries and concurrent submissions without second charge", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 4 }),
    });
    await harness.seedSession();
    const input = createInput(INPUT_SENTINEL, "synthetic_replay_key_001");
    const first = await harness.caller.job.create(input);
    const replay = await harness.caller.job.create(input);
    expect(replay).toEqual(first);
    expect(harness.client.charges).toBe(1);
    expect(harness.client.jobs.size).toBe(1);

    const conflict = await failureOf(
      harness.caller.job.create(createInput("SYNTHETIC_CHANGED_INPUT", input.idempotencyKey)),
    );
    expect(conflict.code).toBe("BAD_REQUEST");
    expect(harness.client.charges).toBe(1);
    expect(harness.client.jobs.size).toBe(1);

    const concurrentInput = createInput(
      "SYNTHETIC_CONCURRENT_INPUT",
      "synthetic_concurrent_key_001",
    );
    const [left, right] = await Promise.all([
      harness.caller.job.create(concurrentInput),
      harness.caller.job.create(concurrentInput),
    ]);
    expect(left.jobId).toBe(right.jobId);
    expect(left.expiresAt).toBe(right.expiresAt);
    expect(harness.client.charges).toBe(2);
    expect(harness.client.jobs.size).toBe(2);
  });

  it("recovers a lost status response after admission without duplicate charge", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 2 }),
    });
    await harness.seedSession();
    const input = createInput(INPUT_SENTINEL, "synthetic_lost_response_key");
    harness.client.failStatusReads = 1;
    const firstFailure = await failureOf(harness.caller.job.create(input));
    expect(firstFailure.code).toBe("SERVICE_UNAVAILABLE");
    expect(retryOf(firstFailure)).toBe(1);
    expect(harness.client.charges).toBe(1);
    expect(harness.client.jobs.size).toBe(1);

    const retried = await harness.caller.job.create(input);
    expect(retried.jobId).toMatch(/^job_/);
    expect(harness.client.charges).toBe(1);
    expect(harness.client.jobs.size).toBe(1);
    expect(harness.client.submitCalls).toBe(2);
    expect(harness.client.statusCalls).toBe(2);
  });
});

describe("public job rate limits, origin guard, and storage outages", () => {
  it("applies the T-010 request-window guard before staging", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 5 }),
      envOverrides: { APPLYSMART_RATE_LIMIT_IP_REQUESTS: "2" },
    });
    await harness.seedSession();
    await harness.caller.job.create(createInput("SYNTHETIC_LIMIT_ONE", "synthetic_limit_key_1"));
    await harness.caller.job.create(createInput("SYNTHETIC_LIMIT_TWO", "synthetic_limit_key_2"));
    const rejected = await failureOf(
      harness.caller.job.create(createInput("SYNTHETIC_LIMIT_THREE", "synthetic_limit_key_3")),
    );
    expect(rejected.code).toBe("TOO_MANY_REQUESTS");
    expect(rejected.message).toBe("Too many requests. Try again shortly.");
    expect(retryOf(rejected)).toBeGreaterThanOrEqual(1);
    expect(harness.client.submitCalls).toBe(2);
    expect((harness.stagingStore as SpyStagingStore).stageCalls).toBe(2);
    expect(JSON.stringify(rejected)).not.toContain("rl:");
  });

  it("enforces the shared same-origin mutation guard for create and cancel", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 2 }),
    });
    await harness.seedSession();
    const created = await harness.caller.job.create(createInput());
    const staging = harness.stagingStore as SpyStagingStore;
    const stagingBefore = staging.stageCalls;
    const submitsBefore = harness.client.submitCalls;

    harness.headers.set("origin", "http://evil.example");
    const badCreate = await failureOf(
      harness.caller.job.create(createInput("SYNTHETIC_OTHER", "synthetic_other_key_1")),
    );
    expect(badCreate.code).toBe("FORBIDDEN");
    const badCancel = await failureOf(harness.caller.job.cancel({ jobId: created.jobId }));
    expect(badCancel.code).toBe("FORBIDDEN");
    expect(staging.stageCalls).toBe(stagingBefore);
    expect(harness.client.submitCalls).toBe(submitsBefore);
    expect(harness.client.cancelCalls).toBe(0);

    harness.headers.delete("origin");
    harness.headers.delete("sec-fetch-site");
    const missing = await failureOf(
      harness.caller.job.create(createInput("SYNTHETIC_OTHER", "synthetic_other_key_1")),
    );
    expect(missing.code).toBe("FORBIDDEN");

    harness.headers.set("origin", ORIGIN);
    harness.headers.set("sec-fetch-site", "same-origin");
    const cancelled = await harness.caller.job.cancel({ jobId: created.jobId });
    expect(cancelled.status).toBe("cancelled");
  });

  it("derives the daily IP bucket from verified ingress and fails closed without a master", async () => {
    const master = "5".repeat(64);
    const ingress = { verified: true, forwardedFor: "203.0.113.9, 192.0.2.10" };
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 3 }),
      ingress,
      envOverrides: {
        APPLYSMART_RATE_LIMIT_TRUST_PROXY: "true",
        APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET: master,
      },
    });
    await harness.seedSession();
    await harness.caller.job.create(createInput());
    const handle = harness.client.lastSubmit!.input.handle;
    const descriptor = (harness.stagingStore as SpyStagingStore).descriptorForTest(handle)!;
    const windowStart = utcDayStart(harness.clock.now());
    const expectedBucket = deriveIpBucket(master, "192.0.2.10", windowStart);
    expect(descriptor.rules[1]!.key).toBe(
      `rl:ip-daily:${expectedBucket}:${windowStart}`,
    );

    const noMaster = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 3 }),
      ingress,
      envOverrides: { APPLYSMART_RATE_LIMIT_TRUST_PROXY: "true" },
    });
    await noMaster.seedSession();
    const failed = await failureOf(noMaster.caller.job.create(createInput()));
    expect(failed.code).toBe("SERVICE_UNAVAILABLE");
    expect(retryOf(failed)).toBe(1);
    expect((noMaster.stagingStore as SpyStagingStore).stageCalls).toBe(0);
    expect(noMaster.client.submitCalls).toBe(0);
  });

  it("maps control-plane errors, staging outage, and session-store outage safely", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 3 }),
    });
    await harness.seedSession();
    harness.client.submitError = new InternalAiError("E_RATE_LIMITED", 429, 7);
    const limited = await failureOf(harness.caller.job.create(createInput()));
    expect(limited.code).toBe("TOO_MANY_REQUESTS");
    expect(limited.message).toBe("Too many requests. Try again shortly.");
    expect(retryOf(limited)).toBe(7);
    expect(harness.client.charges).toBe(0);

    harness.client.submitError = new InternalAiError("E_INPUT_INVALID", 400);
    const invalid = await failureOf(harness.caller.job.create(createInput()));
    expect(invalid.code).toBe("BAD_REQUEST");

    harness.client.submitError = new InternalAiError("E_UNAVAILABLE", 503);
    const unavailable = await failureOf(harness.caller.job.create(createInput()));
    expect(unavailable.code).toBe("SERVICE_UNAVAILABLE");
    expect(retryOf(unavailable)).toBe(1);

    const stagingFailure = await makeHarness({
      stagingStore: {
        async stage() {
          throw new StagingUnavailableError();
        },
        async invalidate() {
          return { deleted: 0, complete: true };
        },
      },
    });
    await stagingFailure.seedSession();
    const stageError = await failureOf(stagingFailure.caller.job.create(createInput()));
    expect(stageError.code).toBe("SERVICE_UNAVAILABLE");
    expect(retryOf(stageError)).toBe(1);
    expect(stagingFailure.client.submitCalls).toBe(0);

    const failingStore = await makeHarness({ store: new FailingSessionStore() });
    failingStore.headers.set("cookie", `applysmart_session=${signSessionId("A".repeat(43), COOKIE_SECRET)}`);
    const sid = verifySignedCookie(
      signSessionId("A".repeat(43), COOKIE_SECRET),
      COOKIE_SECRET,
    );
    expect(sid).toBe("A".repeat(43));
    for (const operation of [
      failingStore.caller.job.create(createInput()),
      failingStore.caller.job.status({ jobId: `job_${"a".repeat(20)}` }),
      failingStore.caller.job.result({ jobId: `job_${"a".repeat(20)}` }),
      failingStore.caller.job.cancel({ jobId: `job_${"a".repeat(20)}` }),
    ]) {
      const error = await failureOf(operation);
      expect(error.code).toBe("SERVICE_UNAVAILABLE");
      expect(error.message).toBe("The service is temporarily unavailable.");
      expect(retryOf(error)).toBe(1);
      expect(JSON.stringify(error)).not.toContain("Session storage");
    }
    expect(failingStore.client.submitCalls).toBe(0);
  });
});

describe("public job status, result, and cancel mapping", () => {
  it("maps every status state, sanitizes errors, and keeps reads non-mutating", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 2 }),
    });
    await harness.seedSession();
    const created = await harness.caller.job.create(createInput());
    (harness.store as MemorySessionStore).writes.length = 0;
    harness.rateLimitStore.writes.length = 0;
    harness.headers.delete("sec-fetch-site");
    const states: Array<JobStatus["state"]> = [
      "queued",
      "running",
      "succeeded",
      "failed",
      "cancelled",
      "expired",
    ];
    for (const state of states) {
      harness.client.setState(created.jobId, state, {
        phase: state === "running" ? "executing" : state,
        progress: state === "succeeded" ? 100 : 25,
        warnings: ["SYNTHETIC_WARNING"],
        error:
          state === "failed" || state === "cancelled"
            ? { code: "E_INTERNAL", message: ERROR_SENTINEL }
            : null,
      });
      const view = await harness.caller.job.status({ jobId: created.jobId });
      expect(view.status).toBe(state);
      expect(view.jobId).toBe(created.jobId);
      expect(view.tool).toBe("resume_analyzer");
      expect(view.expiresAt).toBe(ISO_EXPIRES);
      expect(view.warnings).toEqual(["SYNTHETIC_WARNING"]);
      if (state === "failed") {
        expect(view.error).toEqual({ code: "E_INTERNAL", message: "Something went wrong." });
        expect(JSON.stringify(view)).not.toContain(ERROR_SENTINEL);
      }
      expect(JSON.stringify(view)).not.toContain(INPUT_SENTINEL);
    }
    expect((harness.store as MemorySessionStore).writes).toEqual([]);
    expect(harness.rateLimitStore.writes).toEqual([]);
    expect(harness.client.statusRequestIds).toContain("req_t025_test_001");
  });

  it("returns results only for succeeded jobs and maps all terminal/error cases safely", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 4 }),
    });
    const first = await harness.seedSession();
    const created = await harness.caller.job.create(createInput());

    for (const state of ["queued", "running", "failed", "cancelled", "expired"] as const) {
      harness.client.setState(created.jobId, state);
      const error = await failureOf(harness.caller.job.result({ jobId: created.jobId }));
      expect(error.code).toBe("NOT_FOUND");
      expect(error.message).toBe("This result is no longer available.");
    }

    harness.client.markSucceeded(created.jobId, { stub: true });
    const result = await harness.caller.job.result({ jobId: created.jobId });
    expect(result).toMatchObject({
      schemaVersion: "1.0.0",
      jobId: created.jobId,
      tool: "resume_analyzer",
      result: { stub: true },
      warnings: [],
      usage: { inputTokens: 0, outputTokens: 0, llmCalls: 0, retries: 0, durationMs: 0 },
    });
    expect(JSON.stringify(result)).not.toContain(INPUT_SENTINEL);

    // Foreign session sees the same NOT_FOUND for status and result.
    const foreignSid = createSessionId();
    await harness.store.create(
      foreignSid,
      {
        created: harness.clock.now(),
        lastSeen: harness.clock.now(),
        absoluteExpiry: harness.clock.now() + 3600,
      },
      3600,
    );
    (harness.stagingStore as SpyStagingStore).startSession(foreignSid);
    const foreignCookie = signSessionId(foreignSid, COOKIE_SECRET);
    harness.headers.set("cookie", `applysmart_session=${foreignCookie}`);
    for (const operation of [
      harness.caller.job.status({ jobId: created.jobId }),
      harness.caller.job.result({ jobId: created.jobId }),
      harness.caller.job.cancel({ jobId: created.jobId }),
    ]) {
      const error = await failureOf(operation);
      expect(error.code).toBe("NOT_FOUND");
      expect(error.message).toBe("This result is no longer available.");
    }

    harness.headers.set("cookie", `applysmart_session=${first.cookie}`);
    harness.client.resultError = new InternalAiError("E_NOT_FOUND", 404);
    const missing = await failureOf(harness.caller.job.result({ jobId: created.jobId }));
    expect(missing.code).toBe("NOT_FOUND");
    expect(missing.message).toBe("This result is no longer available.");

    harness.client.statusTransform = (status) => ({ ...status, jobId: "job_ffffffffffffffffffff" });
    const mismatch = await failureOf(harness.caller.job.status({ jobId: created.jobId }));
    expect(mismatch.code).toBe("SERVICE_UNAVAILABLE");
  });

  it("maps cancel results and races across queued, running, and every terminal state", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 4 }),
    });
    await harness.seedSession();
    const queued = await harness.caller.job.create(createInput("SYNTHETIC_CANCEL_1", "synthetic_cancel_key_1"));
    const queuedCancel = await harness.caller.job.cancel({ jobId: queued.jobId });
    expect(queuedCancel.status).toBe("cancelled");
    expect(queuedCancel.error).toEqual({ code: "E_CANCELLED", message: "Cancelled." });
    const repeatCancel = await harness.caller.job.cancel({ jobId: queued.jobId });
    expect(repeatCancel.status).toBe("cancelled");

    const running = await harness.caller.job.create(createInput("SYNTHETIC_CANCEL_2", "synthetic_cancel_key_2"));
    harness.client.setState(running.jobId, "running", { phase: "executing", progress: 40 });
    const runningCancel = await harness.caller.job.cancel({ jobId: running.jobId });
    expect(runningCancel.status).toBe("running");
    expect(runningCancel.phase).toBe("cancelling");

    for (const terminal of ["succeeded", "failed", "cancelled", "expired"] as const) {
      const job = await harness.caller.job.create(
        createInput(`SYNTHETIC_TERMINAL_${terminal}`, `synthetic_terminal_${terminal}`),
      );
      harness.client.setState(job.jobId, terminal, { phase: terminal });
      const result = await harness.caller.job.cancel({ jobId: job.jobId });
      expect(result.status).toBe(terminal);
    }
    expect(harness.client.cancelRequestIds.every((id) => id === "req_t025_test_001")).toBe(true);

    const missing = await failureOf(
      harness.caller.job.cancel({ jobId: `job_${"f".repeat(20)}` }),
    );
    expect(missing.code).toBe("NOT_FOUND");
    expect(missing.message).toBe("This result is no longer available.");
  });

  it("releases active capacity on every terminal state before accepting a new job", async () => {
    const harness = await makeHarness({
      client: new FakeJobControlClient({ activeCap: 1, rateLimitRetry: 7 }),
    });
    await harness.seedSession();
    let previousId: string | null = null;
    for (const [index, terminal] of (
      ["succeeded", "failed", "cancelled", "expired"] as const
    ).entries()) {
      if (previousId !== null) {
        harness.client.setState(previousId, terminal, { phase: terminal });
      }
      const created = await harness.caller.job.create(
        createInput(`SYNTHETIC_ACTIVE_${index}`, `synthetic_active_key_${index}`),
      );
      previousId = created.jobId;
      if (index === 0) {
        const rejected = await failureOf(
          harness.caller.job.create(createInput("SYNTHETIC_BLOCKED", "synthetic_blocked_key")),
        );
        expect(rejected.code).toBe("TOO_MANY_REQUESTS");
        expect(retryOf(rejected)).toBe(7);
      }
    }
    expect(harness.client.charges).toBe(4);
  });

  it("maps status errors exhaustively without leaking driver text", async () => {
    const harness = await makeHarness();
    await harness.seedSession();
    const created = await harness.caller.job.create(createInput());
    const mappings: Array<[string, number, string]> = [
      ["E_INPUT_INVALID", 400, "BAD_REQUEST"],
      ["E_INPUT_TOO_LARGE", 413, "PAYLOAD_TOO_LARGE"],
      ["E_NOT_FOUND", 404, "NOT_FOUND"],
      ["E_RATE_LIMITED", 429, "TOO_MANY_REQUESTS"],
      ["E_UNAVAILABLE", 503, "SERVICE_UNAVAILABLE"],
      ["E_INTERNAL", 500, "INTERNAL_SERVER_ERROR"],
    ];
    for (const [code, status, expected] of mappings) {
      harness.client.statusError = new InternalAiError(code, status, 5);
      const error = await failureOf(harness.caller.job.status({ jobId: created.jobId }));
      expect(error.code, code).toBe(expected);
      expect(JSON.stringify(error)).not.toContain(ERROR_SENTINEL);
      if (expected === "TOO_MANY_REQUESTS") expect(retryOf(error)).toBe(5);
    }
  });
});
