/**
 * Next.js instrumentation hook: runs once when the server starts.
 *
 * It logs one redacted configuration summary. It is skipped during
 * `next build` and outside the Node.js runtime so that a build never requires
 * runtime secrets.
 */
import { ConfigurationError, getServerEnv, toSafeSummary } from "@/server/config/env";

export async function register(): Promise<void> {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  if (process.env.NEXT_PHASE === "phase-production-build") return;

  try {
    const summary = toSafeSummary(getServerEnv());
    console.info(`[config] loaded ${JSON.stringify(summary)}`);
  } catch (error) {
    if (error instanceof ConfigurationError) {
      // Variable names only; never the supplied values. Rethrow so the server
      // does not keep running with invalid configuration.
      console.error(`[config] ${error.message}`);
    }
    throw error;
  }
}
