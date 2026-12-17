/** Reusable rate-limit rules and enforcement, independent of tRPC. */

import type { ServerEnv } from "@/server/config/env";
import type { Clock } from "@/server/session/types";
import { deriveIpBucket } from "./ip";
import { RateLimitRejectedError, RateLimitUnavailableError } from "./errors";
import {
  type LimitRule,
  type RateLimitScope,
  type RateLimitStore,
  globalBucket,
} from "./limiter";

export const DAY_SECONDS = 86_400;
const BUCKET_PATTERN = /^[0-9a-f]{64}$/;

export interface RateLimitRuntime {
  env: ServerEnv;
  clock: Clock;
  store: RateLimitStore;
}

export function utcDayStart(now: number): number {
  return Math.floor(now / DAY_SECONDS) * DAY_SECONDS;
}

function dailyRule(
  scope: RateLimitScope,
  bucket: string,
  limit: number,
  now: number,
): LimitRule {
  const windowStart = utcDayStart(now);
  return { scope, bucket, limit, windowStart, windowEnd: windowStart + DAY_SECONDS };
}

/** The three daily rules, built but never charged here (D-046 staging). */
export function dailyRules(
  sessionBinding: string,
  ipBucket: string,
  env: ServerEnv,
  now: number,
): LimitRule[] {
  return [
    dailyRule("session-daily", sessionBinding, env.rateLimitSessionDaily, now),
    dailyRule("ip-daily", ipBucket, env.rateLimitIpDaily, now),
    dailyRule("global-daily", globalBucket(), env.rateLimitGlobalDaily, now),
  ];
}

/** Short request window aligned to the epoch; a crossing window keeps its epoch bucket. */
export function ipRequestRule(bucket: string, env: ServerEnv, now: number): LimitRule {
  const width = env.rateLimitIpWindow;
  const windowStart = Math.floor(now / width) * width;
  return {
    scope: "ip-request",
    bucket,
    limit: env.rateLimitIpRequests,
    windowStart,
    windowEnd: windowStart + width,
  };
}

/** Builds the short-window rule with a bucket derived from its window start. */
export function ipRequestRuleForGroup(
  group: string,
  masterKey: string,
  env: ServerEnv,
  now: number,
): LimitRule {
  const width = env.rateLimitIpWindow;
  const windowStart = Math.floor(now / width) * width;
  const bucket = deriveIpBucket(masterKey, group, windowStart);
  return {
    scope: "ip-request",
    bucket,
    limit: env.rateLimitIpRequests,
    windowStart,
    windowEnd: windowStart + width,
  };
}

export async function enforceRateLimit(
  runtime: RateLimitRuntime,
  rules: LimitRule[],
): Promise<void> {
  let result;
  try {
    result = await runtime.store.consume(rules);
  } catch {
    throw new RateLimitUnavailableError();
  }
  if (!result.allowed) throw new RateLimitRejectedError(result.retryAfterSeconds);
}

export interface JobQuotaInput {
  /** One-way session binding (64 lowercase hex), never a raw session ID. */
  sessionBinding: string;
  /** Pseudonymous IP bucket (64 lowercase hex). */
  ipBucket: string;
  /** Current active-job count supplied by the caller (T-024/T-025). */
  activeJobs: number;
}

/** Builds the combined job-submission rules without consuming anything. */
export function buildJobQuotaRules(
  input: JobQuotaInput,
  env: ServerEnv,
  now: number,
): LimitRule[] {
  if (!BUCKET_PATTERN.test(input.sessionBinding) || !BUCKET_PATTERN.test(input.ipBucket)) {
    throw new Error("Invalid quota identifier.");
  }
  if (!Number.isSafeInteger(input.activeJobs) || input.activeJobs < 0) {
    throw new Error("Invalid active job count.");
  }
  if (input.activeJobs >= env.rateLimitSessionActive) {
    throw new RateLimitRejectedError(DAY_SECONDS);
  }
  return [
    dailyRule("session-daily", input.sessionBinding, env.rateLimitSessionDaily, now),
    dailyRule("ip-daily", input.ipBucket, env.rateLimitIpDaily, now),
    dailyRule("global-daily", globalBucket(), env.rateLimitGlobalDaily, now),
  ];
}

/** Atomic combined consume for the future job-submission path (T-024/T-025). */
export async function consumeJobQuota(
  runtime: RateLimitRuntime,
  input: JobQuotaInput,
): Promise<void> {
  const rules = buildJobQuotaRules(input, runtime.env, runtime.clock.now());
  await enforceRateLimit(runtime, rules);
}
