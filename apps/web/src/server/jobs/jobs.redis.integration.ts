/**
 * T-025 isolated web-to-signed-AI job workflow integration runner.
 *
 * Runs inside a cached node:22-alpine container on an invocation-owned internal
 * Docker network next to the built web image, AI API, worker, and a portless
 * non-persistent Redis. Uses only synthetic fixtures; no model calls.
 *
 * Environment:
 *   APPLYSMART_TEST_WEB_URL        e.g. http://web:3000
 *   APPLYSMART_TEST_REDIS_URL      e.g. redis://redis:6379/0
 *   APPLYSMART_TEST_CONTROL_DIR    shared marker dir for worker phase handoff
 *   APPLYSMART_INTERNAL_HMAC_SECRET synthetic internal signing value
 */

import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { existsSync, writeFileSync } from "node:fs";
import path from "node:path";
import { createClient, type RedisClientType } from "redis";

const WEB_URL = (process.env.APPLYSMART_TEST_WEB_URL ?? "http://web:3000").replace(/\/$/, "");
const ORIGIN = WEB_URL;
const rawRedisUrl = process.env.APPLYSMART_TEST_REDIS_URL;
const rawControlDir = process.env.APPLYSMART_TEST_CONTROL_DIR;
const rawHmacSecret = process.env.APPLYSMART_INTERNAL_HMAC_SECRET;
if (!rawRedisUrl || !rawControlDir || !rawHmacSecret) {
  throw new Error("required integration environment is missing");
}
const REDIS_URL: string = rawRedisUrl;
const CONTROL_DIR: string = rawControlDir;
const HMAC_SECRET: string = rawHmacSecret;

const INPUT_A = "SYNTHETIC_T025_INPUT_A_SENTINEL";
const INPUT_B = "SYNTHETIC_T025_INPUT_B_SENTINEL";
const INPUT_C = "SYNTHETIC_T025_INPUT_C_SENTINEL";
const CONTROL_SECRET = "SENTINEL_CONTROL_SECRET_T025";

interface TrpcResult {
  status: number;
  body: unknown;
  headers: Headers;
  data: unknown;
  error?: {
    code?: string;
    message?: string;
    retryAfterSeconds?: number;
    requestId?: string;
  };
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function parseBody(text: string): unknown {
  if (text.length === 0) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}

function extractData(body: unknown): unknown {
  if (!isRecord(body)) return undefined;
  const result = body.result;
  if (!isRecord(result)) return undefined;
  const data = result.data;
  if (isRecord(data) && "json" in data) return data.json;
  return data;
}

function extractError(body: unknown): TrpcResult["error"] {
  if (!isRecord(body)) return undefined;
  const raw = isRecord(body.error)
    ? isRecord(body.error.json)
      ? body.error.json
      : body.error
    : undefined;
  if (raw === undefined) return undefined;
  const data = isRecord(raw.data) ? raw.data : isRecord(raw.shape) && isRecord(raw.shape.data) ? raw.shape.data : {};
  const code = typeof data.code === "string" ? data.code : typeof raw.code === "string" ? raw.code : undefined;
  const message = typeof raw.message === "string" ? raw.message : undefined;
  const retryAfterSeconds =
    typeof data.retryAfterSeconds === "number" ? data.retryAfterSeconds : undefined;
  const requestId = typeof data.requestId === "string" ? data.requestId : undefined;
  return {
    ...(code === undefined ? {} : { code }),
    ...(message === undefined ? {} : { message }),
    ...(retryAfterSeconds === undefined ? {} : { retryAfterSeconds }),
    ...(requestId === undefined ? {} : { requestId }),
  };
}

async function callTrpc(
  kind: "query" | "mutation",
  procedure: string,
  input: unknown,
  cookie?: string,
): Promise<TrpcResult> {
  const headers: Record<string, string> = {
    accept: "application/json",
    origin: ORIGIN,
    "sec-fetch-site": "same-origin",
  };
  if (cookie !== undefined) headers.cookie = cookie;
  let response: Response;
  if (kind === "query") {
    const query =
      input === undefined
        ? ""
        : `?input=${encodeURIComponent(JSON.stringify(input))}`;
    response = await fetch(`${WEB_URL}/api/trpc/${procedure}${query}`, {
      method: "GET",
      headers,
      redirect: "error",
    });
  } else {
    headers["content-type"] = "application/json";
    response = await fetch(`${WEB_URL}/api/trpc/${procedure}`, {
      method: "POST",
      headers,
      body: JSON.stringify(input ?? {}),
      redirect: "error",
    });
  }
  const text = await response.text();
  const body = parseBody(text);
  return {
    status: response.status,
    body,
    headers: response.headers,
    data: extractData(body),
    error: extractError(body),
  };
}

function cookieFromHeaders(headers: Headers): string {
  const withCookies = headers as Headers & { getSetCookie?: () => string[] };
  const values =
    typeof withCookies.getSetCookie === "function"
      ? withCookies.getSetCookie()
      : [headers.get("set-cookie") ?? ""];
  for (const value of values) {
    const first = value.split(";")[0] ?? "";
    if (first.startsWith("applysmart_session=")) return first;
  }
  return "";
}

async function waitFor(
  description: string,
  predicate: () => boolean | Promise<boolean>,
  timeoutMs = 30_000,
): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await predicate()) return;
    await delay(100);
  }
  throw new Error(`timed out waiting for ${description}`);
}

async function waitForWeb(): Promise<void> {
  await waitFor(
    "web health",
    async () => {
      try {
        const response = await fetch(`${WEB_URL}/health`, { redirect: "error" });
        return response.status === 200;
      } catch {
        return false;
      }
    },
    45_000,
  );
}

async function keyCount(redis: RedisClientType, pattern: string): Promise<number> {
  const keys = await redis.keys(pattern);
  return keys.length;
}

function assertNoLeak(value: unknown, forbidden: readonly string[]): void {
  const text = typeof value === "string" ? value : JSON.stringify(value);
  for (const item of forbidden) {
    assert.equal(text.includes(item), false, "private value must not leak");
  }
}

async function main(): Promise<void> {
  await waitForWeb();

  const ensure = await callTrpc("mutation", "session.ensure", {});
  assert.equal(ensure.status, 200);
  const cookie = cookieFromHeaders(ensure.headers);
  assert.equal(cookie.startsWith("applysmart_session="), true);
  const sid = cookie.slice("applysmart_session=".length).split(".")[0] ?? "";
  const binding = createHmac("sha256", HMAC_SECRET).update(sid).digest("hex");
  const observer = createClient({ url: REDIS_URL });
  await observer.connect();

  try {
    assert.equal(await observer.exists(`sess:${sid}`), 1);
    const windowStart = Math.floor(Date.now() / 1000 / 86_400) * 86_400;
    const sessionDailyKey = `rl:session-daily:${binding}:${windowStart}`;
    const forbidden = [
      INPUT_A,
      INPUT_B,
      INPUT_C,
      binding,
      sid,
      cookie,
      HMAC_SECRET,
      "hdl_",
      CONTROL_SECRET,
    ];

    // Phase 1: worker is intentionally not started; queued cancel + replay.
    const createdA = await callTrpc(
      "mutation",
      "job.create",
      {
        tool: "resume_analyzer",
        input: { text: INPUT_A },
        idempotencyKey: "synthetic_t025_web_key_1",
      },
      cookie,
    );
    assert.equal(createdA.status, 200);
    assert.deepEqual(
      Object.keys(isRecord(createdA.data) ? createdA.data : {}).sort(),
      ["expiresAt", "jobId", "status"],
    );
    const jobA = (createdA.data as { jobId: string; status: string; expiresAt: string }).jobId;
    assert.match(jobA, /^job_[A-Za-z0-9_-]{16,54}$/);
    assert.equal((createdA.data as { status: string }).status, "queued");
    assert.ok(!Number.isNaN(Date.parse((createdA.data as { expiresAt: string }).expiresAt)));
    assertNoLeak(createdA.body, forbidden);
    assert.equal(await observer.get(sessionDailyKey), "1");
    assert.equal(await observer.exists(`active:${binding}`), 1);

    const cancelledA = await callTrpc(
      "mutation",
      "job.cancel",
      { jobId: jobA },
      cookie,
    );
    assert.equal(cancelledA.status, 200);
    assert.equal((cancelledA.data as { jobId: string }).jobId, jobA);
    assert.equal((cancelledA.data as { status: string }).status, "cancelled");
    assert.deepEqual((cancelledA.data as { error: unknown }).error, {
      code: "E_CANCELLED",
      message: "Cancelled.",
    });
    assertNoLeak(cancelledA.body, forbidden);
    assert.equal(await observer.get(sessionDailyKey), "1");
    assert.equal(await observer.exists(`active:${binding}`), 0);

    const replayA = await callTrpc(
      "mutation",
      "job.create",
      {
        tool: "resume_analyzer",
        input: { text: INPUT_A },
        idempotencyKey: "synthetic_t025_web_key_1",
      },
      cookie,
    );
    assert.equal(replayA.status, 200);
    assert.equal((replayA.data as { jobId: string }).jobId, jobA);
    assert.equal((replayA.data as { status: string }).status, "cancelled");
    assert.equal(await observer.get(sessionDailyKey), "1");

    const conflictA = await callTrpc(
      "mutation",
      "job.create",
      {
        tool: "resume_analyzer",
        input: { text: "SYNTHETIC_T025_CHANGED_INPUT" },
        idempotencyKey: "synthetic_t025_web_key_1",
      },
      cookie,
    );
    assert.equal(conflictA.status, 400);
    assert.equal(conflictA.error?.code, "BAD_REQUEST");
    assertNoLeak(conflictA.body, forbidden);
    assert.equal(await observer.get(sessionDailyKey), "1");

    const statusA = await callTrpc("query", "job.status", { jobId: jobA }, cookie);
    assert.equal(statusA.status, 200);
    assert.equal((statusA.data as { status: string }).status, "cancelled");
    assertNoLeak(statusA.body, forbidden);

    const resultA = await callTrpc("query", "job.result", { jobId: jobA }, cookie);
    assert.equal(resultA.status, 404);
    assert.equal(resultA.error?.code, "NOT_FOUND");
    assertNoLeak(resultA.body, forbidden);

    // Hand off to host to start the worker, then wait for its marker.
    writeFileSync(path.join(CONTROL_DIR, "phase1.done"), "1");
    await waitFor(
      "worker ready marker",
      () => existsSync(path.join(CONTROL_DIR, "worker.ready")),
      45_000,
    );

    const createdB = await callTrpc(
      "mutation",
      "job.create",
      {
        tool: "resume_analyzer",
        input: { text: INPUT_B },
        idempotencyKey: "synthetic_t025_web_key_2",
      },
      cookie,
    );
    assert.equal(createdB.status, 200);
    const jobB = (createdB.data as { jobId: string }).jobId;
    assert.notEqual(jobB, jobA);
    assert.match(jobB, /^job_[A-Za-z0-9_-]{16,54}$/);
    assertNoLeak(createdB.body, forbidden);
    assert.equal(await observer.get(sessionDailyKey), "2");

    let terminalStatus = "";
    let terminalData: unknown;
    for (let attempt = 0; attempt < 150; attempt += 1) {
      const status = await callTrpc("query", "job.status", { jobId: jobB }, cookie);
      assert.equal(status.status, 200);
      assertNoLeak(status.body, forbidden);
      const data = status.data as { status?: string };
      if (data.status === "succeeded") {
        terminalStatus = "succeeded";
        terminalData = status.data;
        break;
      }
      assert.notEqual(data.status, "failed");
      assert.notEqual(data.status, "cancelled");
      assert.notEqual(data.status, "expired");
      await delay(100);
    }
    assert.equal(terminalStatus, "succeeded");
    assert.equal((terminalData as { jobId: string }).jobId, jobB);

    const resultB = await callTrpc("query", "job.result", { jobId: jobB }, cookie);
    assert.equal(resultB.status, 200);
    const resultData = resultB.data as {
      jobId: string;
      tool: string;
      result: { stub?: boolean };
      usage: { inputTokens: number; outputTokens: number; llmCalls: number };
    };
    assert.equal(resultData.jobId, jobB);
    assert.equal(resultData.tool, "resume_analyzer");
    assert.equal(resultData.result.stub, true);
    assert.deepEqual(resultData.usage, {
      inputTokens: 0,
      outputTokens: 0,
      llmCalls: 0,
      retries: 0,
      durationMs: 0,
    });
    assertNoLeak(resultB.body, forbidden);
    assert.equal(await observer.exists(`job:${jobB}`), 1);
    assert.equal(await observer.exists(`job:result:${jobB}`), 1);
    assert.equal(await observer.exists(`active:${binding}`), 0);

    // Phase 3: session-daily limit (2) rejects a third distinct job with a
    // safe 429, Retry-After header, and no charge/new job.
    const limitedC = await callTrpc(
      "mutation",
      "job.create",
      {
        tool: "resume_analyzer",
        input: { text: INPUT_C },
        idempotencyKey: "synthetic_t025_web_key_3",
      },
      cookie,
    );
    assert.equal(limitedC.status, 429);
    assert.equal(limitedC.error?.code, "TOO_MANY_REQUESTS");
    const retryHeader = limitedC.headers.get("retry-after");
    assert.ok(retryHeader !== null && /^\d+$/.test(retryHeader));
    const retryHeaderValue = Number(retryHeader);
    assert.ok(retryHeaderValue >= 1 && retryHeaderValue <= 60);
    assert.equal(limitedC.error?.retryAfterSeconds, retryHeaderValue);
    assertNoLeak(limitedC.body, forbidden);
    assert.equal(await observer.get(sessionDailyKey), "2");
    assert.equal(await keyCount(observer, "job:job_*"), 2);

    // Session deletion triggers real signed AI purge; only bounded rl:* counters remain.
    const deleted = await callTrpc(
      "mutation",
      "session.delete",
      { confirm: true },
      cookie,
    );
    assert.equal(deleted.status, 200);
    assert.deepEqual(deleted.data, { status: "deleted" });
    assert.equal(await keyCount(observer, "job:*"), 0);
    assert.equal(await keyCount(observer, "admit:*"), 0);
    assert.equal(await keyCount(observer, "idem:*"), 0);
    assert.equal(await keyCount(observer, "sess:*"), 0);
    assert.equal(await observer.exists(`session_jobs:${binding}`), 0);
    assert.equal(await observer.exists(`active:${binding}`), 0);

    const postPurge = await callTrpc("query", "job.status", { jobId: jobB }, cookie);
    assert.equal(postPurge.status, 401);
    assert.equal(postPurge.error?.code, "UNAUTHORIZED");
    assertNoLeak(postPurge.body, forbidden);

    process.stdout.write(
      `${JSON.stringify({
        workflow: "t025_web_signed_ai_stub",
        sessionEnsure: ensure.status,
        createA: createdA.status,
        cancelA: "cancelled",
        replaySameJob: true,
        conflictCode: conflictA.error?.code,
        resultA: resultA.status,
        createB: createdB.status,
        terminalB: terminalStatus,
        resultB: resultB.status,
        stubResult: resultData.result.stub,
        limitedC: limitedC.status,
        retryAfterSeconds: retryHeaderValue,
        sessionDailyAfter: await observer.get(sessionDailyKey),
        remainingJobKeys: await keyCount(observer, "job:*"),
        remainingSessionKeys: await keyCount(observer, "sess:*"),
        remainingAdmitKeys: await keyCount(observer, "admit:*"),
        remainingIdemKeys: await keyCount(observer, "idem:*"),
        remainingRlKeys: await keyCount(observer, "rl:*"),
        postPurgeStatus: postPurge.status,
      })}\n`,
    );
    process.stdout.write("TOTAL 1 passed\n");
  } finally {
    await observer.quit().catch(() => {});
  }
}

await main();
