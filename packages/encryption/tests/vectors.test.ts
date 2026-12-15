// @vitest-environment node
import { createHmac } from "node:crypto";
import { describe, expect, it } from "vitest";
import { deriveKek } from "../src/kdf";
import { base64urlEncode, utf8 } from "../src/format";
import { deriveRecordKey } from "../src/records";

const FAST = { memoryKiB: 1024, iterations: 2, parallelism: 1, hashLength: 32 };

function hex(bytes: Uint8Array): string {
  return Buffer.from(bytes).toString("hex");
}

function hkdfSha256(ikm: Uint8Array, salt: Uint8Array, info: Uint8Array, length: number): Uint8Array {
  const prk = createHmac("sha256", salt).update(ikm).digest();
  let previous = Buffer.alloc(0);
  const output: Buffer[] = [];
  for (let counter = 1; Buffer.concat(output).length < length; counter++) {
    previous = createHmac("sha256", prk)
      .update(Buffer.concat([previous, info, Buffer.from([counter])]))
      .digest();
    output.push(previous);
  }
  return new Uint8Array(Buffer.concat(output).subarray(0, length));
}

describe("published known-answer vectors", () => {
  it("Argon2id v1.3 (RFC 9106 parameter set, cross-checked with a reference implementation)", async () => {
    const key = await deriveKek("password", utf8("somesalt"), FAST);
    // RFC 9106 §3 parameters m=1024,t=2,p=1,hashLen=32. The expected value was
    // cross-checked with Node's crypto.argon2 reference and hash-wasm; no
    // application constant was invented for this test.
    expect(hex(key)).toBe("ec57ec9c0eaf51eeea2e92ffdcaa9cdee478f1927215b515b7b8d66657f41ed9");
  });

  it("HKDF-SHA-256 RFC 5869 test case 1 through WebCrypto", async () => {
    const ikm = Buffer.alloc(22, 0x0b);
    const salt = Buffer.from("000102030405060708090a0b0c", "hex");
    const info = Buffer.from("f0f1f2f3f4f5f6f7f8f9", "hex");
    const base = await crypto.subtle.importKey("raw", ikm, "HKDF", false, ["deriveBits"]);
    const bits = await crypto.subtle.deriveBits(
      { name: "HKDF", hash: "SHA-256", salt, info },
      base,
      42 * 8,
    );
    expect(hex(new Uint8Array(bits))).toBe(
      "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865",
    );
  });

  it("AES-256-GCM NIST zero key/IV empty-plaintext vector", async () => {
    const key = await crypto.subtle.importKey("raw", new Uint8Array(32), "AES-GCM", false, [
      "encrypt",
    ]);
    const result = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv: new Uint8Array(12) },
      key,
      new Uint8Array(),
    );
    expect(hex(new Uint8Array(result))).toBe("530f8afbc74536b9a963b4f1c4cb738b");
  });

  it("record key uses HKDF with salt=id and the versioned type info", async () => {
    const vaultKey = new Uint8Array(32).fill(7);
    const id = "11111111-1111-4111-8111-111111111111";
    const info = utf8("applysmart/record/v1/resume");
    const expected = hkdfSha256(vaultKey, utf8(id), info, 32);
    const key = await deriveRecordKey(vaultKey, id, "resume");
    expect(hex(key)).toBe(hex(expected));
    expect(base64urlEncode(expected)).toHaveLength(43);
  });
});
