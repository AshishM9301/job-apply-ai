import type { SessionPurgeClient } from "./types";

/**
 * Local purge seam for T-008. It reports success and performs no network I/O.
 * T-024 replaces this with the authenticated internal AI call.
 */
export class LocalNoopPurgeClient implements SessionPurgeClient {
  async purgeSessionBinding(): Promise<void> {
    return;
  }
}
