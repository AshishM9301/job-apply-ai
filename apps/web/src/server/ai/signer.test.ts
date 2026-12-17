import { afterEach, describe, expect, it, vi } from "vitest";
import {
  buildCanonicalString,
  hashBody,
  INTERNAL_HEADERS,
  pathOnly,
  signInternalRequest,
} from "./canonical";
import { createInternalHeaders, generateNonce, InternalSigningError } from "./signer";

/** Literal cross-language vector, identical in the AI test suite. */
export const VECTOR = {
  secret: "test-vector-secret-0123456789abcdef",
  timestamp: "1700000000",
  nonce: "ABCDEFGHIJKLMNOPQRSTUV",
  method: "POST",
  path: "/internal/v1/jobs",
  body: '{"tool":"resume_analyzer"}',
  bodySha256: "2d384245ef8d14ed909f1274ce20e2405366b7b3b1161f813e075dc22fee128a",
  signature: "7fad30b886d31e709a00267750dae1cc3119d2216642e72a5ca2df687e3a21e0",
} as const;

const body = new TextEncoder().encode(VECTOR.body);

afterEach(() => {
  vi.restoreAllMocks();
});

describe("canonical signing string", () => {
  it("matches the fixed cross-language vector", () => {
    expect(hashBody(body)).toBe(VECTOR.bodySha256);
    expect(
      buildCanonicalString(
        VECTOR.timestamp,
        VECTOR.nonce,
        VECTOR.method,
        VECTOR.path,
        body,
      ),
    ).toBe(
      `${VECTOR.timestamp}\n${VECTOR.nonce}\n${VECTOR.method}\n${VECTOR.path}\n${VECTOR.bodySha256}`,
    );
    expect(
      signInternalRequest(
        VECTOR.secret,
        VECTOR.timestamp,
        VECTOR.nonce,
        VECTOR.method,
        VECTOR.path,
        body,
      ),
    ).toBe(VECTOR.signature);
  });

  it("hashes an empty body as SHA-256 of the empty string", () => {
    expect(hashBody(new Uint8Array())).toBe(
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    );
  });

  it("strips query strings and fragments from the signed path", () => {
    expect(pathOnly("/internal/v1/jobs?x=1#frag")).toBe("/internal/v1/jobs");
  });

  it.each([
    ["method case", VECTOR.method.toLowerCase(), VECTOR.path, body],
    ["path", VECTOR.method, "/internal/v1/other", body],
    ["body byte", VECTOR.method, VECTOR.path, new TextEncoder().encode(`${VECTOR.body}x`)],
  ])("changes the signature when %s changes", (_label, method, path, bytes) => {
    const signature = signInternalRequest(
      VECTOR.secret,
      VECTOR.timestamp,
      VECTOR.nonce,
      method as string,
      path as string,
      bytes as Uint8Array,
    );
    expect(signature).not.toBe(VECTOR.signature);
  });

  it("changes the signature when the timestamp or nonce changes", () => {
    expect(
      signInternalRequest(
        VECTOR.secret,
        "1700000001",
        VECTOR.nonce,
        VECTOR.method,
        VECTOR.path,
        body,
      ),
    ).not.toBe(VECTOR.signature);
    expect(
      signInternalRequest(
        VECTOR.secret,
        VECTOR.timestamp,
        "AAAAAAAAAAAAAAAAAAAAAA",
        VECTOR.method,
        VECTOR.path,
        body,
      ),
    ).not.toBe(VECTOR.signature);
  });
});

describe("internal request headers", () => {
  it("uses exact names and a 22-character base64url nonce", () => {
    const headers = createInternalHeaders(VECTOR.secret, VECTOR.method, VECTOR.path, body, {
      now: () => 1_700_000_000,
      nonce: () => VECTOR.nonce,
      requestId: () => "req_vector1234",
    });

    expect(Object.keys(headers).sort()).toEqual(
      Object.values(INTERNAL_HEADERS).sort(),
    );
    expect(headers[INTERNAL_HEADERS.timestamp]).toBe(VECTOR.timestamp);
    expect(headers[INTERNAL_HEADERS.nonce]).toBe(VECTOR.nonce);
    expect(headers[INTERNAL_HEADERS.signature]).toBe(VECTOR.signature);
    expect(headers[INTERNAL_HEADERS.requestId]).toBe("req_vector1234");
    expect(generateNonce()).toHaveLength(22);
    expect(generateNonce()).toMatch(/^[A-Za-z0-9_-]{22}$/);
  });

  it("rejects a path with a query string or fragment", () => {
    expect(() =>
      createInternalHeaders(VECTOR.secret, VECTOR.method, `${VECTOR.path}?x=1`, body),
    ).toThrow(InternalSigningError);
    expect(() =>
      createInternalHeaders(VECTOR.secret, VECTOR.method, `${VECTOR.path}#x`, body),
    ).toThrow(InternalSigningError);
  });

  it("rejects a malformed nonce", () => {
    expect(() =>
      createInternalHeaders(VECTOR.secret, VECTOR.method, VECTOR.path, body, {
        nonce: () => "too-short",
      }),
    ).toThrow(InternalSigningError);
  });

  it.each(["post", "Post", "POST ", ""])(
    "rejects a non-canonical signing method %j (RV42-SUG-001)",
    (method) => {
      expect(() =>
        createInternalHeaders(VECTOR.secret, method, VECTOR.path, body),
      ).toThrow(InternalSigningError);
    },
  );

  it("never logs or throws the secret or signature material", () => {
    const logs: string[] = [];
    vi.spyOn(console, "info").mockImplementation((...args) => logs.push(args.join(" ")));
    vi.spyOn(console, "error").mockImplementation((...args) => logs.push(args.join(" ")));

    const sentinelSecret = "SENTINEL-SECRET-DO-NOT-LOG-0123456789";
    const headers = createInternalHeaders(sentinelSecret, VECTOR.method, VECTOR.path, body, {
      now: () => 1_700_000_000,
      nonce: () => VECTOR.nonce,
    });
    let message = "";
    try {
      createInternalHeaders(sentinelSecret, VECTOR.method, `${VECTOR.path}?x=1`, body);
    } catch (error) {
      message = (error as Error).message;
    }

    const combined = [...logs, message, JSON.stringify(headers)].join("\n");
    expect(combined).not.toContain(sentinelSecret);
    expect(combined).not.toContain("SENTINEL");
  });
});
