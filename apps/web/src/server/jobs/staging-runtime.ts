/** Shared process-scoped Redis staging client lifecycle for job admission (T-025). */

import { StagingUnavailableError } from "@/server/rate-limit/errors";
import { RedisStagingStore, type StagingStore } from "@/server/rate-limit/staging";

let sharedStore: RedisStagingStore | null = null;
let sharedUrl: string | null = null;

/** Return the process-wide lazy Redis staging store, or fail closed. */
export function getSharedStagingStore(url: string | null): StagingStore {
  if (url === null || url.trim() === "") throw new StagingUnavailableError();
  if (sharedStore === null || sharedUrl !== url) {
    const previous = sharedStore;
    sharedStore = new RedisStagingStore(url);
    sharedUrl = url;
    if (previous !== null) void previous.close();
  }
  return sharedStore;
}

/** Close and forget the shared staging store (tests / runtime cleanup). */
export async function closeSharedStagingStore(): Promise<void> {
  const current = sharedStore;
  sharedStore = null;
  sharedUrl = null;
  if (current !== null) await current.close();
}
