/** Privacy-preserving client grouping (D-042). Raw IPs and forwarding chains
 * never leave this module; only ephemeral HMAC bucket IDs are returned.
 * Forwarding headers are interpreted ONLY from server-verified ingress. */

import { createHmac, randomBytes } from "node:crypto";
import { isIP } from "node:net";

export const UNKNOWN_GROUP = "applysmart/rl-unknown-group/v1";
const MAX_XFF_BYTES = 1024;
const MAX_XFF_ENTRIES = 16;
const DAY_SECONDS = 86_400;

const IPV4 = /^(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})$/;
const HEX_MASTER = /^[0-9a-f]{64}$/;
const PLACEHOLDER_MASTERS = new Set([
  "0".repeat(64),
  "a".repeat(64),
  "f".repeat(64),
  "0123456789abcdef".repeat(4),
]);

/**
 * Server-only ingress provenance. `verified` can only be set by a trusted
 * server-side adapter (T-050), never from request headers. The Fetch adapter
 * used today supplies no verified ingress.
 */
export interface IngressIdentity {
  verified: boolean;
  forwardedFor: string | null;
}

export const UNVERIFIED_INGRESS: IngressIdentity = {
  verified: false,
  forwardedFor: null,
};

/** Generated once per process; used only for the shared unknown bucket locally. */
let processLocalKey: string | undefined;
export function getProcessLocalKey(): string {
  processLocalKey ??= randomBytes(32).toString("hex");
  return processLocalKey;
}

/** True only for a 64-hex representation of at least 32 CSPRNG bytes. Format
 * is validated; randomness itself cannot be verified from a string. */
export function isConfiguredMaster(value: string | undefined): value is string {
  return (
    value !== undefined &&
    HEX_MASTER.test(value) &&
    !PLACEHOLDER_MASTERS.has(value.toLowerCase())
  );
}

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

/** Normalizes every legal IPv4-mapped IPv6 representation (dotted or hex). */
function mappedIpv4(groups: number[]): string | null {
  // ::ffff:a.b.c.d = 0:0:0:0:0:ffff:high:low
  if (groups.slice(0, 5).some((group) => group !== 0) || groups[5] !== 0xffff) return null;
  const high = groups[6] ?? 0;
  const low = groups[7] ?? 0;
  return `${high >> 8}.${high & 0xff}.${low >> 8}.${low & 0xff}`;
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
  if (isIP(value) !== 6) return null;

  // Dotted IPv4-mapped form carries dots, which the group parser rejects.
  const dottedLiteral = /^::ffff:(.+)$/i.exec(value);
  if (dottedLiteral !== null && IPV4.test(dottedLiteral[1] ?? "")) {
    return canonicalIpv4(dottedLiteral[1] ?? "");
  }

  const groups = ipv6Groups(value);
  if (groups === null) return null;
  const dottedMapped = mappedIpv4(groups);
  if (dottedMapped !== null) return canonicalIpv4(dottedMapped);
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
  return entries;
}

/**
 * Resolve a group only from verified server ingress. Every chain entry must be
 * a strict IP literal; any invalid entry (selected or not) maps the whole
 * request to the shared unknown bucket.
 */
export function resolveGroup(
  ingress: IngressIdentity,
  options: IpResolutionOptions,
): string {
  if (!ingress.verified || !options.trustProxy || ingress.forwardedFor === null) {
    return UNKNOWN_GROUP;
  }
  const entries = strictEntries(ingress.forwardedFor);
  if (entries === null || entries.length < options.trustedHops) return UNKNOWN_GROUP;
  const groups = entries.map((entry) => canonicalizeGroup(entry));
  if (groups.some((group) => group === null)) return UNKNOWN_GROUP;
  const selected = groups[groups.length - options.trustedHops];
  return selected ?? UNKNOWN_GROUP;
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

/** Bucket for all requests whose client address cannot be verified. */
export function deriveUnknownBucket(masterKey: string, windowStartEpoch: number): string {
  return deriveIpBucket(masterKey, UNKNOWN_GROUP, windowStartEpoch);
}
