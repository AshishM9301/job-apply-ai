import { createHmac } from "node:crypto";
import { describe, expect, it } from "vitest";
import {
  UNKNOWN_GROUP,
  UNVERIFIED_INGRESS,
  canonicalizeGroup,
  deriveDayKey,
  deriveIpBucket,
  deriveUnknownBucket,
  getProcessLocalKey,
  isConfiguredMaster,
  resolveGroup,
  type IngressIdentity,
} from "./ip";

const DAY = 86_400;
const NOW = 1_700_000_000;
/** Synthetic test key only; production requires an operator-generated master. */
const TEST_KEY = "9".repeat(64);

function verified(forwardedFor: string | null): IngressIdentity {
  return { verified: true, forwardedFor };
}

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

  it("normalizes every legal IPv4-mapped IPv6 representation to IPv4", () => {
    for (const value of [
      "::ffff:192.168.0.1",
      "::FFFF:192.168.0.1",
      "::ffff:c0a8:1",
      "0:0:0:0:0:ffff:c0a8:0001",
    ]) {
      expect(canonicalizeGroup(value), value).toBe("192.168.0.1");
    }
  });
});

describe("verified ingress boundary", () => {
  const opts = { trustProxy: true, trustedHops: 1 };

  it("never trusts unverified ingress or a config flag alone", () => {
    expect(resolveGroup(UNVERIFIED_INGRESS, opts)).toBe(UNKNOWN_GROUP);
    expect(
      resolveGroup(UNVERIFIED_INGRESS, { trustProxy: false, trustedHops: 1 }),
    ).toBe(UNKNOWN_GROUP);
    expect(resolveGroup({ verified: true, forwardedFor: null }, opts)).toBe(UNKNOWN_GROUP);
    expect(resolveGroup(verified("192.0.2.4"), { trustProxy: false, trustedHops: 1 })).toBe(
      UNKNOWN_GROUP,
    );
  });

  it("selects the right-most configured hop from verified ingress only", () => {
    const chain = "203.0.113.9, 198.51.100.7, 192.0.2.4";
    expect(resolveGroup(verified(chain), opts)).toBe("192.0.2.4");
    expect(resolveGroup(verified(chain), { trustProxy: true, trustedHops: 2 })).toBe(
      "198.51.100.7",
    );
  });

  it("validates the entire chain: invalid entries anywhere map to unknown", () => {
    expect(resolveGroup(verified("not-an-ip, 192.0.2.4"), opts)).toBe(UNKNOWN_GROUP);
    expect(resolveGroup(verified("192.0.2.4, 999.1.1.1"), opts)).toBe(UNKNOWN_GROUP);
    expect(resolveGroup(verified("192.0.2.4:80, 192.0.2.5"), opts)).toBe(UNKNOWN_GROUP);
    expect(resolveGroup(verified("192.0.2.4, [::1]"), opts)).toBe(UNKNOWN_GROUP);
  });

  it("accepts a valid left-side prefix and enforces bounds/hops", () => {
    const ingress = verified("203.0.113.9, 198.51.100.7, 192.0.2.4");
    expect(resolveGroup(ingress, opts)).toBe("192.0.2.4");
    expect(resolveGroup(verified("192.0.2.4"), { trustProxy: true, trustedHops: 2 })).toBe(
      UNKNOWN_GROUP,
    );
    expect(resolveGroup(verified("x".repeat(2000)), opts)).toBe(UNKNOWN_GROUP);
    expect(
      resolveGroup(
        verified(Array.from({ length: 17 }, () => "192.0.2.4").join(",")),
        opts,
      ),
    ).toBe(UNKNOWN_GROUP);
  });
});

describe("secure key material", () => {
  it("validates only 64-hex representations and rejects known placeholders", () => {
    expect(isConfiguredMaster(TEST_KEY)).toBe(true);
    expect(isConfiguredMaster("0".repeat(64))).toBe(false);
    expect(isConfiguredMaster("a".repeat(64))).toBe(false);
    expect(isConfiguredMaster("f".repeat(64))).toBe(false);
    expect(isConfiguredMaster("0123456789abcdef".repeat(4))).toBe(false);
    expect(isConfiguredMaster("short")).toBe(false);
    expect(isConfiguredMaster(undefined)).toBe(false);
  });

  it("generates one process-local CSPRNG key", () => {
    const key = getProcessLocalKey();
    expect(key).toMatch(/^[0-9a-f]{64}$/);
    expect(getProcessLocalKey()).toBe(key);
  });
});

describe("HMAC bucket derivation", () => {
  it("matches independent Node HMAC vectors and is deterministic", () => {
    const dayNumber = Math.floor(NOW / DAY);
    const key = deriveDayKey(TEST_KEY, dayNumber);
    const expectedKey = createHmac("sha256", TEST_KEY)
      .update(`applysmart/rl-ip-key/v1|${dayNumber}`)
      .digest("hex");
    expect(key).toBe(expectedKey);

    const bucket = deriveIpBucket(TEST_KEY, "192.168.0.1", NOW);
    const expectedBucket = createHmac("sha256", Buffer.from(expectedKey, "hex"))
      .update("applysmart/rl-ip-bucket/v1|192.168.0.1")
      .digest("hex");
    expect(bucket).toBe(expectedBucket);
    expect(bucket).toMatch(/^[0-9a-f]{64}$/);
    expect(deriveIpBucket(TEST_KEY, "192.168.0.1", NOW)).toBe(bucket);
  });

  it("changes by UTC day/group/master; unknown uses a fixed constant", () => {
    const first = deriveIpBucket(TEST_KEY, "192.168.0.1", NOW);
    expect(deriveIpBucket(TEST_KEY, "192.168.0.1", NOW + DAY)).not.toBe(first);
    expect(deriveIpBucket(TEST_KEY, "192.168.0.2", NOW)).not.toBe(first);
    const unknown = deriveUnknownBucket(TEST_KEY, NOW);
    expect(unknown).toBe(deriveIpBucket(TEST_KEY, UNKNOWN_GROUP, NOW));
    expect(unknown).not.toBe("192.168.0.1");
    expect(deriveIpBucket(`${TEST_KEY}1`.slice(1), "192.168.0.1", NOW)).not.toBe(first);
  });
});
