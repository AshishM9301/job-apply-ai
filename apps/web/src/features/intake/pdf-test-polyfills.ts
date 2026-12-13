/**
 * Test-only polyfills for typed-array methods used by PDF.js.
 *
 * PDF.js 6 calls `Uint8Array.prototype.toHex` (and friends) which modern
 * browsers provide but the Node runtime running Vitest may not. This file is
 * imported only by tests; it never ships to the browser.
 */

interface TypedArrayExtensions {
  toHex?: () => string;
  toBase64?: () => string;
}

export function installTypedArrayPolyfills(): void {
  const proto = Uint8Array.prototype as Uint8Array & TypedArrayExtensions;

  if (typeof proto.toHex !== "function") {
    Object.defineProperty(proto, "toHex", {
      configurable: true,
      writable: true,
      value: function toHex(this: Uint8Array): string {
        return Array.from(this, (byte) => byte.toString(16).padStart(2, "0")).join("");
      },
    });
  }

  if (typeof proto.toBase64 !== "function") {
    Object.defineProperty(proto, "toBase64", {
      configurable: true,
      writable: true,
      value: function toBase64(this: Uint8Array): string {
        return Buffer.from(this).toString("base64");
      },
    });
  }
}
