/**
 * Next.js instrumentation hook: runs once when the server starts.
 *
 * It emits one structured `config.loaded` event containing only derived counts
 * from the existing safe summary. It is skipped during `next build` and outside
 * the Node.js runtime so that a build never requires runtime secrets.
 */
import { ConfigurationError, getServerEnv, toSafeSummary } from "@/server/config/env";
import { logEvent } from "@/server/observability/logger";

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? Math.floor(value)
    : 0;
}

export async function register(): Promise<void> {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  if (process.env.NEXT_PHASE === "phase-production-build") return;

  try {
    const summary = toSafeSummary(getServerEnv());
    const missing = typeof summary.missing_production_required === "string"
      ? summary.missing_production_required.split(",").filter((name) => name.length > 0).length
      : 0;
    logEvent("INFO", "config.loaded", {
      counts: {
        missingProductionRequired: missing,
        sessionIdleTtl: count(summary.session_idle_ttl),
        sessionAbsoluteTtl: count(summary.session_absolute_ttl),
        resultRetention: count(summary.result_retention),
        rateLimitSessionDaily: count(summary.rate_limit_session_daily),
      },
    });
  } catch (error) {
    // Variable names only are known to ConfigurationError; never log values.
    logEvent("ERROR", "config.invalid", { errorCode: "E_CONFIGURATION" });
    if (error instanceof ConfigurationError) {
      throw error;
    }
    throw error;
  }
}
