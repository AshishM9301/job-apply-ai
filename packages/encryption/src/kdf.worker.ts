/** Typed Argon2 worker protocol. The passphrase never leaves the worker reply. */

import { VaultError, type VaultErrorCode } from "./errors";
import { base64urlDecode, base64urlEncode } from "./format";
import { deriveKek, type KdfParameters } from "./kdf";

export interface DeriveRequest {
  id: number;
  type: "derive";
  passphrase: string;
  salt: string;
  params: KdfParameters;
}

export type WorkerReply =
  | { id: number; ok: true; key: string }
  | { id: number; ok: false; code: VaultErrorCode };

/** Unit-testable message handler; error replies carry codes only. */
export async function handleMessage(message: unknown): Promise<WorkerReply> {
  if (
    typeof message !== "object" ||
    message === null ||
    (message as DeriveRequest).type !== "derive" ||
    typeof (message as DeriveRequest).id !== "number"
  ) {
    return { id: -1, ok: false, code: "E_VAULT_INVALID_INPUT" };
  }
  const request = message as DeriveRequest;
  if (
    typeof request.passphrase !== "string" ||
    typeof request.salt !== "string" ||
    typeof request.params !== "object" ||
    request.params === null
  ) {
    return { id: request.id, ok: false, code: "E_VAULT_INVALID_INPUT" };
  }
  try {
    const salt = base64urlDecode(request.salt);
    const key = await deriveKek(request.passphrase, salt, request.params);
    salt.fill(0);
    return { id: request.id, ok: true, key: base64urlEncode(key) };
  } catch (error) {
    const code = error instanceof VaultError ? error.code : "E_VAULT_KDF_FAILED";
    return { id: request.id, ok: false, code };
  }
}

const workerScope = globalThis as unknown as {
  onmessage?: (event: { data: unknown }) => void;
  postMessage?: (reply: WorkerReply) => void;
};

if (typeof workerScope.postMessage === "function") {
  workerScope.onmessage = (event) => {
    void handleMessage(event.data).then((reply) => {
      workerScope.postMessage?.(reply);
    });
  };
}
