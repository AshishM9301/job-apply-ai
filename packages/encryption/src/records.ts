/** Per-record HKDF keys and AES-256-GCM record encryption. */

import { fail } from "./errors";
import {
  base64urlDecode,
  base64urlEncode,
  NONCE_BYTES,
  RECORD_TYPES,
  recordAad,
  utf8,
  validateRecord,
  type RecordType,
  type VaultRecordV1,
} from "./format";

function randomBytes(length: number): Uint8Array {
  return crypto.getRandomValues(new Uint8Array(length));
}

/** HKDF-SHA-256 with salt = record id and info = applysmart/record/v1/<type>. */
export async function deriveRecordKey(
  vaultKey: Uint8Array,
  id: string,
  type: RecordType,
): Promise<Uint8Array> {
  if (!RECORD_TYPES.includes(type)) fail("E_VAULT_FORMAT");
  const base = await crypto.subtle.importKey("raw", vaultKey as BufferSource, "HKDF", false, [
    "deriveBits",
  ]);
  const bits = await crypto.subtle.deriveBits(
    {
      name: "HKDF",
      hash: "SHA-256",
      salt: utf8(id) as BufferSource,
      info: utf8(`applysmart/record/v1/${type}`) as BufferSource,
    },
    base,
    256,
  );
  return new Uint8Array(bits);
}

async function importRecordKey(raw: Uint8Array): Promise<CryptoKey> {
  return await crypto.subtle.importKey("raw", raw as BufferSource, "AES-GCM", false, [
    "encrypt",
    "decrypt",
  ]);
}

export async function encryptRecord(
  vaultKey: Uint8Array,
  type: RecordType,
  plaintext: string,
  id: string = crypto.randomUUID(),
): Promise<VaultRecordV1> {
  if (!RECORD_TYPES.includes(type)) fail("E_VAULT_FORMAT");
  const nonce = randomBytes(NONCE_BYTES);
  const key = await importRecordKey(await deriveRecordKey(vaultKey, id, type));
  const ciphertext = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: nonce as BufferSource, additionalData: recordAad(1, type, id) as BufferSource },
    key,
    utf8(plaintext) as BufferSource,
  );
  const now = new Date().toISOString();
  return {
    id,
    type,
    version: 1,
    nonce: base64urlEncode(nonce),
    ciphertext: base64urlEncode(new Uint8Array(ciphertext)),
    createdAt: now,
    updatedAt: now,
  };
}

export async function decryptRecord(
  vaultKey: Uint8Array,
  value: unknown,
  expectedType?: RecordType,
): Promise<string> {
  const record = validateRecord(value);
  if (expectedType !== undefined && record.type !== expectedType) {
    fail("E_VAULT_TAMPERED");
  }
  const nonce = base64urlDecode(record.nonce, NONCE_BYTES);
  const ciphertext = base64urlDecode(record.ciphertext);
  const key = await importRecordKey(await deriveRecordKey(vaultKey, record.id, record.type));
  try {
    const plaintext = await crypto.subtle.decrypt(
      {
        name: "AES-GCM",
        iv: nonce as BufferSource,
        additionalData: recordAad(record.version, record.type, record.id) as BufferSource,
      },
      key,
      ciphertext as BufferSource,
    );
    return new TextDecoder().decode(plaintext);
  } catch {
    fail("E_VAULT_TAMPERED");
  }
}
