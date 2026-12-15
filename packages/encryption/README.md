# packages/encryption

Client-only vault cryptography for ApplySmart (T-040). No UI, no storage, no server use.

**Rule:** this package is browser/worker-only. Server code must never import
`@applysmart/encryption` or any module under `packages/encryption`.

## Library

- `hash-wasm` `4.13.0` (MIT, exact-pinned) supplies Argon2id v1.3 from a locally
  bundled WebAssembly module (base64-inlined, no CDN or runtime `fetch`).
- All other primitives are WebCrypto: AES-256-GCM, HKDF-SHA-256, `crypto.getRandomValues`.
- No custom crypto, no PBKDF2 fallback, no recovery key, no install/postinstall scripts.

## Public API

- `createVault(passphrase, derive?)` → header + in-memory `VaultState`.
- `unlockVault(passphrase, header, derive?)` → state or a value-free error code.
- `changePassphrase(state, passphrase, derive?)` → new header re-wrapping the same vault key.
- `lock(state)` → best-effort zeroization and key-reference drop.
- `encryptRecord(vaultKey, type, plaintext, id?)` / `decryptRecord(vaultKey, record, expectedType?)`.
- `deriveKek`, `deriveRecordKey`, `handleMessage`, `createWorkerDeriver`.

The Argon2 KEK derivation is designed to run inside a module Worker via a typed
message protocol; Node tests inject a direct `DeriveFn` because browser Worker
execution is not part of this task.

Formats, AAD rules, bounds, and error codes follow `PRIVACY.md` §5.3. Errors carry
stable codes only; no passphrase, key, plaintext, ciphertext body, or value is logged.
