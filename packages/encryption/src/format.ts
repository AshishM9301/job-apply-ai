/** Vault format v1 types, strict validation, base64url, and canonical AAD. */

import { fail, type VaultErrorCode } from "./errors";

export const FORMAT_VERSION = 1;
export const SALT_BYTES = 16;
export const NONCE_BYTES = 12;
export const KEY_BYTES = 32;
export const TAG_BYTES = 16;
export const WRAPPED_KEY_BYTES = KEY_BYTES + TAG_BYTES;
export const MIN_MEMORY_KIB = 19456;
export const MAX_MEMORY_KIB = 1024 * 1024;
export const MIN_ITERATIONS = 2;
export const MAX_ITERATIONS = 100;
export const MAX_PASSPHRASE_BYTES = 1024;

export const RECORD_TYPES = [
  "profile",
  "resume",
  "answer",
  "job_description",
  "application",
  "preference",
] as const;
export type RecordType = (typeof RECORD_TYPES)[number];

export interface KdfParams {
  algorithm: "argon2id";
  salt: string;
  memoryKiB: number;
  iterations: number;
  parallelism: number;
  hashLength: number;
}

export interface VaultHeaderV1 {
  formatVersion: 1;
  kdf: KdfParams;
  wrappedKey: { nonce: string; ciphertext: string };
  createdAt: string;
  label?: string;
}

export interface VaultRecordV1 {
  id: string;
  type: RecordType;
  version: 1;
  nonce: string;
  ciphertext: string;
  createdAt: string;
  updatedAt: string;
}

const encoder = new TextEncoder();
const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function utf8(value: string): Uint8Array {
  return encoder.encode(value);
}

export function base64urlEncode(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function base64urlDecode(value: unknown, expectedBytes?: number): Uint8Array {
  if (typeof value !== "string" || !/^[A-Za-z0-9_-]+$/.test(value)) {
    fail("E_VAULT_FORMAT");
  }
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized + "=".repeat((4 - (normalized.length % 4)) % 4);
  let bytes: Uint8Array;
  try {
    const binary = atob(padded);
    bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
  } catch {
    fail("E_VAULT_FORMAT");
  }
  if (expectedBytes !== undefined && bytes.length !== expectedBytes) {
    fail("E_VAULT_FORMAT");
  }
  return bytes;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function exactKeys(value: Record<string, unknown>, keys: string[], code: VaultErrorCode): void {
  const actual = Object.keys(value).sort();
  if (actual.join(",") !== [...keys].sort().join(",")) fail(code);
}

function iso(value: unknown): void {
  if (typeof value !== "string" || Number.isNaN(Date.parse(value))) {
    fail("E_VAULT_FORMAT");
  }
}

export function canonicalHeaderAad(header: VaultHeaderV1): Uint8Array {
  // Fixed order, NUL separators, UTF-8. The label is intentionally excluded.
  return utf8(
    [
      String(header.formatVersion),
      header.kdf.algorithm,
      header.kdf.salt,
      String(header.kdf.memoryKiB),
      String(header.kdf.iterations),
      String(header.kdf.parallelism),
      String(header.kdf.hashLength),
      header.createdAt,
    ].join("\x00"),
  );
}

export function recordAad(formatVersion: number, type: RecordType, id: string): Uint8Array {
  return utf8(`${formatVersion}|${type}|${id}`);
}

type KdfStrength = Omit<KdfParams, "salt">;

function checkKdfStrength(value: Record<string, unknown>): KdfStrength {
  if (value.algorithm !== "argon2id") fail("E_VAULT_WEAK_KDF");
  if (value.hashLength !== KEY_BYTES || value.parallelism !== 1) {
    fail("E_VAULT_WEAK_KDF");
  }
  if (
    typeof value.memoryKiB !== "number" ||
    !Number.isFinite(value.memoryKiB) ||
    !Number.isInteger(value.memoryKiB) ||
    typeof value.iterations !== "number" ||
    !Number.isFinite(value.iterations) ||
    !Number.isInteger(value.iterations)
  ) {
    fail("E_VAULT_FORMAT");
  }
  if (
    value.memoryKiB < MIN_MEMORY_KIB ||
    value.memoryKiB > MAX_MEMORY_KIB ||
    value.iterations < MIN_ITERATIONS ||
    value.iterations > MAX_ITERATIONS
  ) {
    fail("E_VAULT_WEAK_KDF");
  }
  return {
    algorithm: "argon2id",
    memoryKiB: value.memoryKiB,
    iterations: value.iterations,
    parallelism: 1,
    hashLength: KEY_BYTES,
  };
}

/** createVault parameters: strength fields only, with exact shape enforced. */
export function validateKdfStrength(value: unknown): KdfStrength {
  if (!isObject(value)) fail("E_VAULT_FORMAT");
  exactKeys(
    value,
    ["algorithm", "memoryKiB", "iterations", "parallelism", "hashLength"],
    "E_VAULT_FORMAT",
  );
  return checkKdfStrength(value);
}

/** Exact four-field shape accepted by createVault; no injected/normalized keys. */
export function validateKdfParameterShape(
  value: unknown,
): Pick<KdfStrength, "memoryKiB" | "iterations" | "parallelism" | "hashLength"> {
  if (!isObject(value)) fail("E_VAULT_FORMAT");
  exactKeys(value, ["memoryKiB", "iterations", "parallelism", "hashLength"], "E_VAULT_FORMAT");
  if (
    typeof value.memoryKiB !== "number" ||
    !Number.isFinite(value.memoryKiB) ||
    !Number.isInteger(value.memoryKiB) ||
    typeof value.iterations !== "number" ||
    !Number.isFinite(value.iterations) ||
    !Number.isInteger(value.iterations)
  ) {
    fail("E_VAULT_FORMAT");
  }
  if (value.parallelism !== 1 || value.hashLength !== KEY_BYTES) {
    fail("E_VAULT_WEAK_KDF");
  }
  if (
    value.memoryKiB < MIN_MEMORY_KIB ||
    value.memoryKiB > MAX_MEMORY_KIB ||
    value.iterations < MIN_ITERATIONS ||
    value.iterations > MAX_ITERATIONS
  ) {
    fail("E_VAULT_WEAK_KDF");
  }
  return {
    memoryKiB: value.memoryKiB,
    iterations: value.iterations,
    parallelism: 1,
    hashLength: KEY_BYTES,
  };
}

/** Full header KDF validation, including the 16-byte salt. */
export function validateKdfParameters(value: unknown): KdfParams {
  if (!isObject(value)) fail("E_VAULT_FORMAT");
  exactKeys(
    value,
    ["algorithm", "salt", "memoryKiB", "iterations", "parallelism", "hashLength"],
    "E_VAULT_FORMAT",
  );
  const strength = checkKdfStrength(value);
  const salt = base64urlDecode(value.salt, SALT_BYTES);
  return { ...strength, salt: base64urlEncode(salt) };
}

export function validateHeader(value: unknown): VaultHeaderV1 {
  if (!isObject(value)) fail("E_VAULT_FORMAT");
  const hasLabel = Object.prototype.hasOwnProperty.call(value, "label");
  exactKeys(value, hasLabel ? ["formatVersion", "kdf", "wrappedKey", "createdAt", "label"] : ["formatVersion", "kdf", "wrappedKey", "createdAt"], "E_VAULT_FORMAT");
  if (value.formatVersion !== FORMAT_VERSION) fail("E_VAULT_FORMAT");
  const kdf = validateKdfParameters(value.kdf);
  if (!isObject(value.wrappedKey)) fail("E_VAULT_FORMAT");
  exactKeys(value.wrappedKey, ["nonce", "ciphertext"], "E_VAULT_FORMAT");
  base64urlDecode(value.wrappedKey.nonce, NONCE_BYTES);
  base64urlDecode(value.wrappedKey.ciphertext, WRAPPED_KEY_BYTES);
  iso(value.createdAt);
  if (hasLabel && typeof value.label !== "string") fail("E_VAULT_FORMAT");
  return value as unknown as VaultHeaderV1;
}

export function validateRecord(value: unknown): VaultRecordV1 {
  if (!isObject(value)) fail("E_VAULT_FORMAT");
  exactKeys(value, ["id", "type", "version", "nonce", "ciphertext", "createdAt", "updatedAt"], "E_VAULT_FORMAT");
  if (typeof value.id !== "string" || !UUID_V4.test(value.id)) fail("E_VAULT_FORMAT");
  if (typeof value.type !== "string" || !RECORD_TYPES.includes(value.type as RecordType)) {
    fail("E_VAULT_FORMAT");
  }
  if (value.version !== FORMAT_VERSION) fail("E_VAULT_FORMAT");
  base64urlDecode(value.nonce, NONCE_BYTES);
  const ciphertext = base64urlDecode(value.ciphertext);
  if (ciphertext.length <= TAG_BYTES) fail("E_VAULT_TAMPERED");
  iso(value.createdAt);
  iso(value.updatedAt);
  return value as unknown as VaultRecordV1;
}
