/** Privacy-preserving client grouping (D-042). Raw IPs and forwarding headers
 * never leave this module; only ephemeral HMAC bucket IDs are returned. */

import { createHmac } from "node:crypto";
import { isIP } from "node:net";

/** Explicit non-production key. Production requires a configured secret. */
export const DEV_RATE_LIMIT_HMAC_KEY =
  "applysmart-development-only-rate-limit-key-not-for-production";
export const UNKNOWN_GROUP = "applysmart/rl-unknown-group/v1";
const MAX_XFF_BYTES = 1024;
const MAX_XFF_ENTRIES = 16;
const DAY_SECONDS = 86_400;

const IPV4 = /^(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})$/;

function canonicalIpv4(value: string): string | null {
  const match = IPV4.exec(value);
  if (match === null) return null;
  const parts = match.slice(1).map(Number);
  if (parts.some((part) => part > 255)) return null;
  return parts.join(".");
}

function ipv6Groups(value: string): number[] | null {
  if (value.includes(".") || value.includes("%")) return null;
  const halves = value.split("::");
  if (halves.length > 2) return null;
  const parse = (part: string): number[] | null => {
    if (part === "") return [];
    const groups = part.split(":");
    if (groups.some((group) => !/^[0-9a-fA-F]{1,4}$/.test(group))) return null;
    return groups.map((group) => parseInt(group, 16));
  };
  const left = parse(halves[0] ?? "");
  if (left === null) return null;
  if (halves.length === 1) return left.length === 8 ? left : null;
  const right = parse(halves[1] ?? "");
  if (right === null) return null;
  const missing = 8 - left.length - right.length;
  if (missing < 1) return null;
  return [...left, ...new Array<number>(missing).fill(0), ...right];
}

function compressIpv6(groups: number[]): string {
  let bestStart = -1;
  let bestLength = 0;
  for (let index = 0; index < groups.length; ) {
    if (groups[index] !== 0) {
      index += 1;
      continue;
    }
    let end = index;
    while (end < groups.length && groups[end] === 0) end += 1;
    if (end - index > bestLength) {
      bestStart = index;
      bestLength = end - index;
    }
    index = end;
  }
  if (bestLength < 2) return groups.map((group) => group.toString(16)).join(":");
  const left = groups.slice(0, bestStart).map((group) => group.toString(16));
  const right = groups.slice(bestStart + bestLength).map((group) => group.toString(16));
  return `${left.join(":")}::${right.join(":")}`;
}

/** Strict literal → canonical group: IPv4 address, IPv6 /64 network, or null. */
export function canonicalizeGroup(value: unknown): string | null {
  if (typeof value !== "string" || value.length === 0 || value.length > 64) return null;
  if (/[\s\[\]/%@?]/.test(value)) return null;
  if (isIP(value) === 4) return canonicalIpv4(value);

  const mapped = /^::ffff:(.+)$/i.exec(value);
  if (mapped !== null && isIP(value) === 6) {
    return canonicalIpv4(mapped[1] ?? "");
  }
  if (isIP(value) !== 6) return null;
  const groups = ipv6Groups(value);
  if (groups === null) return null;
  return compressIpv6([...groups.slice(0, 4), 0, 0, 0, 0]);
}

export interface IpResolutionOptions {
  trustProxy: boolean;
  trustedHops: number;
}

function strictEntries(raw: string): string[] | null {
  if (raw.length > MAX_XFF_BYTES) return null;
  const entries = raw.split(",").map((entry) => entry.trim());
  if (entries.length === 0 || entries.length > MAX_XFF_ENTRIES) return null;
  if (entries.some((entry) => /[\s\[\]/%@?]/.test(entry))) return null;
  return entries;
}

/** Resolve the right-most trusted X-Forwarded-For entry, or the unknown group. */
export function resolveGroup(
  headers: Headers,
  options: IpResolutionOptions,
): string {
  if (!options.trustProxy) return UNKNOWN_GROUP;
  const raw = headers.get("x-forwarded-for");
  if (raw === null) return UNKNOWN_GROUP;
  const entries = strictEntries(raw);
  if (entries === null || entries.length < options.trustedHops) return UNKNOWN_GROUP;
  const selected = entries[entries.length - options.trustedHops];
  return canonicalizeGroup(selected) ?? UNKNOWN_GROUP;
}

function hmacHex(key: string | Uint8Array, value: string): string {
  return createHmac("sha256", key).update(value).digest("hex");
}

/** Per-UTC-day subkey, derived in memory and never persisted. */
export function deriveDayKey(masterKey: string, dayNumber: number): string {
  return hmacHex(masterKey, `applysmart/rl-ip-key/v1|${dayNumber}`);
}

/** Lowercase 64-hex bucket for a group at a window-start epoch second. */
export function deriveIpBucket(
  masterKey: string,
  group: string,
  windowStartEpoch: number,
): string {
  const day = Math.floor(windowStartEpoch / DAY_SECONDS);
  const dayKey = deriveDayKey(masterKey, day);
  return hmacHex(Buffer.from(dayKey, "hex"), `applysmart/rl-ip-bucket/v1|${group}`);
}

/** Bucket for all requests whose client address cannot be resolved. */
export function deriveUnknownBucket(masterKey: string, windowStartEpoch: number): string {
  return deriveIpBucket(masterKey, UNKNOWN_GROUP, windowStartEpoch);
}
