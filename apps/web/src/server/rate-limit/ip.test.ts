import { createHmac } from "node:crypto";
import { describe, expect, it } from "vitest";
import {
  DEV_RATE_LIMIT_HMAC_KEY,
  UNKNOWN_GROUP,
  canonicalizeGroup,
  deriveDayKey,
  deriveIpBucket,
  deriveUnknownBucket,
  resolveGroup,
} from "./ip";

const DAY = 86_400;
const NOW = 1_700_000_000;

describe("IP canonicalization and grouping", () => {
  it("accepts strict IPv4 literals", () => {
    expect(canonicalizeGroup("192.168.0.1")).toBe("192.168.0.1");
    expect(canonicalizeGroup("203.0.113.7")).toBe("203.0.113.7");
    expect(canonicalizeGroup("0.0.0.0")).toBe("0.0.0.0");
  });

  it("rejects malformed, ported, bracketed, zoned, and URL-shaped inputs", () => {
    for (const value of [
      "1.2.3",
      "999.1.1.1",
      "01.2.3.4",
      "1.2.3.4:80",
      "[::1]",
      "fe80::1%eth0",
      "http://1.2.3.4",
      " 1.2.3.4",
      "1.2.3.4/path",
      "user@1.2.3.4",
      "::ffff:999.1.1.1",
      "",
    ]) {
      expect(canonicalizeGroup(value), value).toBeNull();
    }
  });

  it("canonicalizes IPv6 case/expansion and groups by /64 prefix", () => {
    expect(canonicalizeGroup("2001:0DB8:0000:0000::1")).toBe("2001:db8::");
    expect(canonicalizeGroup("2001:db8:0:0:abcd::1")).toBe("2001:db8::");
    expect(canonicalizeGroup("2001:db8:0:1::1")).toBe("2001:db8:0:1::");
    expect(canonicalizeGroup("2001:db8::")).not.toBe(canonicalizeGroup("2001:db8:0:1::"));
  });

  it("normalizes IPv4-mapped IPv6 to IPv4", () => {
    expect(canonicalizeGroup("::ffff:192.168.0.1")).toBe("192.168.0.1");
    expect(canonicalizeGroup("::ffff:192.168.0.1")).toBe(canonicalizeGroup("192.168.0.1"));
  });
});

describe("trusted-proxy boundary", () => {
  it("ignores every forwarding header when trust is off", () => {
    const headers = new Headers({
      "x-forwarded-for": "203.0.113.9, 198.51.100.7",
      forwarded: 'for=198.51.100.9',
      "x-real-ip": "198.51.100.10",
    });
    expect(resolveGroup(headers, { trustProxy: false, trustedHops: 1 })).toBe(UNKNOWN_GROUP);
    expect(resolveGroup(new Headers(), { trustProxy: false, trustedHops: 1 })).toBe(UNKNOWN_GROUP);
  });

  it("uses only the right-most trusted X-Forwarded-For entry when trust is on", () => {
    const headers = new Headers({
      "x-forwarded-for": "203.0.113.9, 198.51.100.7",
      forwarded: "for=203.0.113.1",
      "x-real-ip": "203.0.113.2",
    });
    expect(resolveGroup(headers, { trustProxy: true, trustedHops: 1 })).toBe("198.51.100.7");
  });

  it("selects the configured hop count from the right", () => {
    const headers = new Headers({
      "x-forwarded-for": "203.0.113.9, 198.51.100.7, 192.0.2.4",
    });
    expect(resolveGroup(headers, { trustProxy: true, trustedHops: 1 })).toBe("192.0.2.4");
    expect(resolveGroup(headers, { trustProxy: true, trustedHops: 2 })).toBe("198.51.100.7");
  });

  it("falls back to the shared unknown bucket for malformed/oversized/short input", () => {
    const opts = { trustProxy: true, trustedHops: 2 };
    expect(resolveGroup(new Headers({ "x-forwarded-for": "192.0.2.4" }), opts)).toBe(
      UNKNOWN_GROUP,
    );
    expect(
      resolveGroup(new Headers({ "x-forwarded-for": "bad, 192.0.2.4" }), opts),
    ).toBe(UNKNOWN_GROUP);
    expect(
      resolveGroup(new Headers({ "x-forwarded-for": "x".repeat(2000) }), opts),
    ).toBe(UNKNOWN_GROUP);
    expect(
      resolveGroup(
        new Headers({ "x-forwarded-for": Array.from({ length: 17 }, () => "192.0.2.4").join(",") }),
        opts,
      ),
    ).toBe(UNKNOWN_GROUP);
  });
});

describe("HMAC bucket derivation", () => {
  it("matches independent Node HMAC vectors and is deterministic", () => {
    const dayNumber = Math.floor(NOW / DAY);
    const key = deriveDayKey(DEV_RATE_LIMIT_HMAC_KEY, dayNumber);
    const expectedKey = createHmac("sha256", DEV_RATE_LIMIT_HMAC_KEY)
      .update(`applysmart/rl-ip-key/v1|${dayNumber}`)
      .digest("hex");
    expect(key).toBe(expectedKey);

    const bucket = deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, "192.168.0.1", NOW);
    const expectedBucket = createHmac("sha256", Buffer.from(expectedKey, "hex"))
      .update("applysmart/rl-ip-bucket/v1|192.168.0.1")
      .digest("hex");
    expect(bucket).toBe(expectedBucket);
    expect(bucket).toMatch(/^[0-9a-f]{64}$/);
    expect(deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, "192.168.0.1", NOW)).toBe(bucket);
  });

  it("changes by UTC day and by group; unknown uses a fixed constant", () => {
    const first = deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, "192.168.0.1", NOW);
    const nextDay = deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, "192.168.0.1", NOW + DAY);
    expect(nextDay).not.toBe(first);
    expect(deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, "192.168.0.2", NOW)).not.toBe(first);
    const unknown = deriveUnknownBucket(DEV_RATE_LIMIT_HMAC_KEY, NOW);
    expect(unknown).toBe(deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, UNKNOWN_GROUP, NOW));
    expect(unknown).not.toBe("192.168.0.1");
  });

  it("master secret change derives different buckets (operator reset)", () => {
    const changed = deriveIpBucket(`${DEV_RATE_LIMIT_HMAC_KEY}-rotated`, "192.168.0.1", NOW);
    expect(changed).not.toBe(deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, "192.168.0.1", NOW));
  });
});
