import { describe, expect, it } from "vitest";
import { logEvent } from "@/server/observability/logger";
import { InternalSessionPurgeClient } from "@/server/session/purge";
import { INTERNAL_HEADERS, signInternalRequest } from "./canonical";
import { InternalAiClient, InternalAiError, resolveInternalAiBaseUrl } from "./client";

const SIGNING_KEY = "synthetic-internal-hmac-secret-0123456789";
const BINDING = "a".repeat(64);
const OTHER_BINDING = "e".repeat(64);
const DIGEST = "c".repeat(64);
const HANDLE = "hdl_" + "b".repeat(64);
const JOB_ID = "job_" + "d".repeat(20);
const NOW = 1_700_000_000;
const NONCE = "ABCDEFGHIJKLMNOPQRSTUV";
const SENTINEL = "SENTINEL_SERVER_DETAIL_DO_NOT_LEAK";

interface FakeResponse {
  status: number;
  body: string;
  headers?: Record<string, string>;
}

interface CapturedRequest {
  url: string;
  method: string;
  headers: Headers;
  body: Uint8Array | undefined;
  redirect: RequestRedirect | undefined;
  signal: AbortSignal | undefined;
}

function makeFetcher(
  responses: Array<FakeResponse | Error>,
  captured: CapturedRequest[] = [],
): typeof fetch {
  let index = 0;
  const impl = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const rawBody = init?.body;
    const body =
      rawBody === undefined
        ? undefined
        : typeof rawBody === "string"
          ? new TextEncoder().encode(rawBody)
          : ArrayBuffer.isView(rawBody)
            ? new Uint8Array(rawBody.buffer, rawBody.byteOffset, rawBody.byteLength)
            : new Uint8Array(rawBody as ArrayBuffer);
    captured.push({
      url:
        typeof input === "string"
          ? input
          : input instanceof URL
            ? input.toString()
            : input.url,
      method: init?.method ?? "GET",
      headers: new Headers(init?.headers),
      body,
      redirect: init?.redirect,
      signal: init?.signal ?? undefined,
    });
    const next = responses[index];
    index += 1;
    if (next === undefined) throw new Error("unexpected fetch");
    if (next instanceof Error) throw next;
    const headers = next.headers ?? {};
    const headerNames = Object.keys(headers);
    return {
      ok: next.status >= 200 && next.status < 300,
      status: next.status,
      headers: {
        get(name: string) {
          const key = headerNames.find((candidate) => candidate.toLowerCase() === name.toLowerCase());
          return key === undefined ? null : (headers[key] ?? null);
        },
      },
      text: async () => next.body,
    } as unknown as Response;
  };
  return impl as unknown as typeof fetch;
}

function clientFor(
  responses: Array<FakeResponse | Error>,
  captured: CapturedRequest[] = [],
): InternalAiClient {
  return new InternalAiClient({
    baseUrl: "http://ai.internal:8000",
    secret: SIGNING_KEY,
    fetchImpl: makeFetcher(responses, captured),
    now: () => NOW,
    nonce: () => NONCE,
  });
}

describe("internal AI client signing and request-ID correlation", () => {
  it("signs the exact purge body/path and matches the actual web logger event", async () => {
    const captured: CapturedRequest[] = [];
    const client = clientFor(
      [
        {
          status: 200,
          body: JSON.stringify({ schemaVersion: "1.0.0", status: "deleted" }),
        },
      ],
      captured,
    );
    const result = await client.purgeSessionBinding(BINDING, {
      requestId: "req_web_purge_1234",
    });
    expect(result).toEqual({ schemaVersion: "1.0.0", status: "deleted" });
    expect(captured).toHaveLength(1);
    const sent = captured[0]!;
    expect(sent.url).toBe(`http://ai.internal:8000/internal/v1/sessions/${BINDING}/purge`);
    expect(sent.method).toBe("POST");
    expect(sent.redirect).toBe("error");
    const bodyBytes = sent.body!;
    expect(new TextDecoder().decode(bodyBytes)).toBe(
      `{"schemaVersion":"1.0.0","sessionBinding":"${BINDING}"}`,
    );
    expect(sent.headers.get(INTERNAL_HEADERS.timestamp)).toBe(String(NOW));
    expect(sent.headers.get(INTERNAL_HEADERS.nonce)).toBe(NONCE);
    expect(sent.headers.get(INTERNAL_HEADERS.requestId)).toBe("req_web_purge_1234");
    expect(sent.headers.get(INTERNAL_HEADERS.signature)).toBe(
      signInternalRequest(
        SIGNING_KEY,
        String(NOW),
        NONCE,
        "POST",
        `/internal/v1/sessions/${BINDING}/purge`,
        bodyBytes,
      ),
    );
    expect(sent.headers.get("content-type")).toBe("application/json");

    const lines: string[] = [];
    logEvent(
      "ERROR",
      "trpc.error",
      { requestId: "req_web_purge_1234", errorCode: "E_UNAVAILABLE" },
      (line) => lines.push(line),
    );
    expect(lines).toHaveLength(1);
    const event = JSON.parse(lines[0]!) as { requestId?: string; service: string };
    expect(event.service).toBe("web");
    expect(event.requestId).toBe(sent.headers.get(INTERNAL_HEADERS.requestId));
  });

  it("supports submit, status, result, and cancel with valid contracts", async () => {
    const captured: CapturedRequest[] = [];
    const now = "2026-12-17T00:00:00Z";
    const client = clientFor(
      [
        {
          status: 202,
          body: JSON.stringify({
            schemaVersion: "1.0.0",
            jobId: JOB_ID,
            state: "queued",
            createdAt: now,
          }),
        },
        {
          status: 200,
          body: JSON.stringify({
            schemaVersion: "1.0.0",
            jobId: JOB_ID,
            tool: "resume_analyzer",
            state: "queued",
            progress: 0,
            phase: "queued",
            createdAt: now,
            updatedAt: now,
            expiresAt: now,
            error: null,
            warnings: [],
          }),
        },
        {
          status: 200,
          body: JSON.stringify({
            schemaVersion: "1.0.0",
            jobId: JOB_ID,
            tool: "resume_analyzer",
            result: { stub: true },
            warnings: [],
            usage: {
              inputTokens: 0,
              outputTokens: 0,
              llmCalls: 0,
              retries: 0,
              durationMs: 0,
            },
          }),
        },
        {
          status: 200,
          body: JSON.stringify({
            schemaVersion: "1.0.0",
            jobId: JOB_ID,
            tool: "resume_analyzer",
            state: "cancelled",
            progress: 0,
            phase: "cancelled",
            createdAt: now,
            updatedAt: now,
            expiresAt: now,
            error: { code: "E_CANCELLED", message: "Cancelled." },
          }),
        },
      ],
      captured,
    );
    const created = await client.submitJob(
      {
        schemaVersion: "1.0.0",
        handle: HANDLE,
        sessionBinding: BINDING,
        idempotencyKey: "synthetic_key_web_1",
        digest: DIGEST,
        tool: "resume_analyzer",
      },
      { requestId: "req_web_submit_1" },
    );
    expect(created.jobId).toBe(JOB_ID);
    expect(captured[0]!.url).toBe("http://ai.internal:8000/internal/v1/jobs");
    expect(captured[0]!.method).toBe("POST");
    expect(captured[0]!.headers.get("content-type")).toBe("application/json");
    expect(captured[0]!.headers.get(INTERNAL_HEADERS.requestId)).toBe("req_web_submit_1");
    expect(captured[0]!.body).toBeInstanceOf(Uint8Array);

    const status = await client.getJobStatus(BINDING, JOB_ID, {
      requestId: "req_web_status_1",
    });
    expect(status.state).toBe("queued");
    expect(captured[1]!.method).toBe("GET");
    expect(captured[1]!.body).toBeUndefined();
    expect(captured[1]!.url).toBe(
      `http://ai.internal:8000/internal/v1/sessions/${BINDING}/jobs/${JOB_ID}`,
    );
    expect(captured[1]!.headers.get(INTERNAL_HEADERS.requestId)).toBe("req_web_status_1");

    const result = await client.getJobResult(BINDING, JOB_ID);
    expect(result.result).toEqual({ stub: true });
    expect(captured[2]!.url).toBe(
      `http://ai.internal:8000/internal/v1/sessions/${BINDING}/jobs/${JOB_ID}/result`,
    );

    const cancelled = await client.cancelJob(BINDING, JOB_ID);
    expect(cancelled.state).toBe("cancelled");
    expect(captured[3]!.url).toBe(
      `http://ai.internal:8000/internal/v1/jobs/${JOB_ID}/cancel`,
    );
    expect(JSON.parse(new TextDecoder().decode(captured[3]!.body!))).toEqual({
      schemaVersion: "1.0.0",
      jobId: JOB_ID,
      sessionBinding: BINDING,
    });
  });

  it("maps HTTP, schema, and network failures to safe value-free errors", async () => {
    const rateLimited = clientFor([
      {
        status: 429,
        body: JSON.stringify({
          schemaVersion: "1.0.0",
          error: { code: "E_RATE_LIMITED", message: SENTINEL },
        }),
        headers: { "Retry-After": "30" },
      },
    ]);
    await expect(rateLimited.purgeSessionBinding(BINDING)).rejects.toMatchObject({
      code: "E_RATE_LIMITED",
      status: 429,
      retryAfterSeconds: 30,
    });

    const badBody = clientFor([{ status: 503, body: `not json ${SENTINEL}` }]);
    let badError: unknown;
    try {
      await badBody.purgeSessionBinding(BINDING);
    } catch (error) {
      badError = error;
    }
    expect(badError).toBeInstanceOf(InternalAiError);
    expect((badError as InternalAiError).code).toBe("E_UNAVAILABLE");
    expect((badError as Error).message).not.toContain(SENTINEL);

    const network = clientFor([new Error(`network ${SENTINEL} ${SIGNING_KEY}`)]);
    await expect(network.purgeSessionBinding(BINDING)).rejects.toMatchObject({
      code: "E_UNAVAILABLE",
      status: 503,
    });

    const invalidShape = clientFor([
      { status: 200, body: JSON.stringify({ status: "deleted" }) },
    ]);
    await expect(invalidShape.purgeSessionBinding(BINDING)).rejects.toMatchObject({
      code: "E_UNAVAILABLE",
    });

    const noFetch: typeof fetch = (async () => {
      throw new Error("fetch should not be called");
    }) as unknown as typeof fetch;
    const validating = new InternalAiClient({
      baseUrl: "http://ai.internal:8000",
      secret: SIGNING_KEY,
      fetchImpl: noFetch,
    });
    await expect(validating.purgeSessionBinding("not-a-binding")).rejects.toMatchObject({
      code: "E_INPUT_INVALID",
    });
    await expect(
      validating.getJobStatus(BINDING, "bad-job"),
    ).rejects.toMatchObject({ code: "E_INPUT_INVALID" });
  });

  it("validates the internal base URL and secret without echoing values", () => {
    expect(resolveInternalAiBaseUrl("http://ai:8000/")).toBe("http://ai:8000");
    expect(resolveInternalAiBaseUrl("https://ai.internal:8443")).toBe(
      "https://ai.internal:8443",
    );
    for (const bad of [
      "http://user:secret@ai:8000",
      "http://ai:8000/path",
      "http://ai:8000?x=1",
      "redis://ai:6379/0",
      "ftp://ai:8000",
      "not a url",
    ]) {
      expect(() => resolveInternalAiBaseUrl(bad)).toThrow(InternalAiError);
      try {
        resolveInternalAiBaseUrl(bad);
      } catch (error) {
        expect((error as Error).message).not.toContain(bad);
        expect((error as Error).message).not.toContain("secret");
      }
    }
    expect(
      () =>
        new InternalAiClient({
          baseUrl: "http://ai.internal:8000",
          secret: "",
          fetchImpl: makeFetcher([]),
        }),
    ).toThrow(InternalAiError);
  });

  it("real purge client rejects partial results and keeps the binding out of errors", async () => {
    const captured: CapturedRequest[] = [];
    const client = clientFor(
      [
        {
          status: 200,
          body: JSON.stringify({
            schemaVersion: "1.0.0",
            status: "partial",
            retryAfter: 30,
          }),
        },
      ],
      captured,
    );
    const purge = new InternalSessionPurgeClient(client);
    let purgeError: unknown;
    try {
      await purge.purgeSessionBinding(OTHER_BINDING);
    } catch (error) {
      purgeError = error;
    }
    expect((purgeError as Error).message).toBe("Purge incomplete.");
    expect((purgeError as Error).message).not.toContain(OTHER_BINDING);
    expect(captured[0]!.headers.get(INTERNAL_HEADERS.signature)).toMatch(/^[0-9a-f]{64}$/);
  });
});
