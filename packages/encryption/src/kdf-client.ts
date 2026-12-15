/** Browser Worker client for the Argon2 derivation protocol. */

import { VaultError } from "./errors";
import { base64urlDecode, base64urlEncode } from "./format";
import type { KdfParameters } from "./kdf";
import type { WorkerReply } from "./kdf.worker";

export type DeriveFn = (passphrase: string, salt: Uint8Array, params: KdfParameters) => Promise<Uint8Array>;

interface Pending {
  resolve: (key: Uint8Array) => void;
  reject: (error: VaultError) => void;
}

/** Create a worker-backed deriver. Node tests inject a direct DeriveFn. */
export function createWorkerDeriver(): DeriveFn {
  const worker = new Worker(new URL("./kdf.worker.ts", import.meta.url), {
    type: "module",
  });
  const pending = new Map<number, Pending>();
  let nextId = 1;

  worker.addEventListener("message", (event: MessageEvent<WorkerReply>) => {
    const reply = event.data;
    const entry = pending.get(reply.id);
    if (entry === undefined) return;
    pending.delete(reply.id);
    if (!reply.ok) {
      entry.reject(new VaultError(reply.code));
      return;
    }
    entry.resolve(base64urlDecode(reply.key));
  });

  return async (passphrase, salt, params) => {
    const id = nextId++;
    return await new Promise<Uint8Array>((resolve, reject) => {
      pending.set(id, { resolve, reject });
      worker.postMessage({
        id,
        type: "derive",
        passphrase,
        salt: base64urlEncode(salt),
        params,
      });
    });
  };
}
