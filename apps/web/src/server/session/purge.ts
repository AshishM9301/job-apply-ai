import { InternalAiClient } from "@/server/ai/client";
import type { SessionPurgeClient } from "./types";

/** Local purge seam kept for offline tests and development injection. */
export class LocalNoopPurgeClient implements SessionPurgeClient {
  async purgeSessionBinding(): Promise<void> {
    return;
  }
}

/**
 * Real signed session-purge client (T-024). Constructs the internal client
 * lazily only when purge is invoked, so missing signing configuration fails
 * closed during deletion without affecting non-purge session operations.
 */
export class InternalSessionPurgeClient implements SessionPurgeClient {
  constructor(private readonly client: InternalAiClient | null = null) {}

  async purgeSessionBinding(
    binding: string,
    context?: { requestId?: string },
  ): Promise<void> {
    const client = this.client ?? InternalAiClient.fromEnv();
    const result = await client.purgeSessionBinding(binding, {
      ...(context?.requestId === undefined ? {} : { requestId: context.requestId }),
    });
    if (result.status !== "deleted") {
      throw new Error("Purge incomplete.");
    }
  }
}
