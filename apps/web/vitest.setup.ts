import "@testing-library/jest-dom/vitest";
import { webcrypto } from "node:crypto";

// jsdom does not implement WebCrypto's subtle/randomUUID. Use Node's real
// WebCrypto so vault crypto tests exercise the actual implementation.
if (!globalThis.crypto?.subtle || typeof globalThis.crypto?.randomUUID !== "function") {
  Object.defineProperty(globalThis, "crypto", {
    value: webcrypto,
    configurable: true,
    writable: true,
  });
}
