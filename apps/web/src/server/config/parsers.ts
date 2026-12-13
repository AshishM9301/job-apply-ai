/**
 * Shared parsers for the environment contract.
 *
 * Semantics MUST match the AI service (`services/ai/src/config/durations.py`).
 * Canonical accept/reject vectors live in `infrastructure/README.md` and are
 * applied by both test suites:
 *
 *   accept: "90s"=90, "30m"=1800, "12h"=43200, "1d"=86400, "45"=45,
 *           " 90s "=90 (trimmed), 45 (number)
 *   reject: "0", "0s", "-5", "abc", "10w", "1.5h", "", 0, -1, over one year
 */

export const MAX_DURATION_SECONDS = 366 * 24 * 60 * 60;

const DURATION_PATTERN = /^(\d+)([smhd])?$/;

const SUFFIX_SECONDS: Record<string, number> = {
  s: 1,
  m: 60,
  h: 3600,
  d: 86400,
};

function assertDuration(seconds: number): number {
  if (!Number.isSafeInteger(seconds) || seconds <= 0) {
    throw new Error("duration must be positive");
  }
  if (seconds > MAX_DURATION_SECONDS) {
    throw new Error("duration exceeds the maximum of one year");
  }
  return seconds;
}

/** Parse a duration into positive whole seconds; messages never echo the value. */
export function parseDuration(value: string | number): number {
  if (typeof value === "number") {
    return assertDuration(value);
  }
  if (typeof value !== "string") {
    throw new Error("duration must be an integer or a duration string");
  }
  const match = DURATION_PATTERN.exec(value.trim());
  if (match === null) {
    throw new Error(
      "duration must look like 90s, 30m, 12h, 1d, or an integer number of seconds",
    );
  }
  const amount = Number(match[1]);
  const suffix = match[2] ?? "s";
  return assertDuration(amount * (SUFFIX_SECONDS[suffix] ?? Number.NaN));
}

/** Every environment value arrives as a string; this reads a positive integer. */
export function parsePositiveInt(value: string | number, max: number): number {
  if (typeof value === "string" && !/^\d+$/.test(value.trim())) {
    throw new Error("must be a positive integer");
  }
  const parsed = typeof value === "number" ? value : Number(value.trim());
  if (!Number.isSafeInteger(parsed) || parsed <= 0) {
    throw new Error("must be a positive integer");
  }
  if (parsed > max) {
    throw new Error(`must not exceed ${max}`);
  }
  return parsed;
}
