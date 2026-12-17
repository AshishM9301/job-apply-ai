import { initTRPC, TRPCError } from "@trpc/server";
import type { ServerEnv } from "@/server/config/env";
import { getServerEnv } from "@/server/config/env";
import { InternalAiClient } from "@/server/ai/client";
import { getRetryAfterSeconds, mapPublicError, safePublicErrorMessage } from "@/server/jobs/errors";
import { getSharedStagingStore } from "@/server/jobs/staging-runtime";
import type { JobControlClient } from "@/server/jobs/types";
import { systemClock } from "@/server/session/clock";
import { DEV_COOKIE_SIGNING_KEY } from "@/server/session/crypto";
import { assertSameOrigin } from "@/server/session/origin";
import { InternalSessionPurgeClient } from "@/server/session/purge";
import type { SessionDeps } from "@/server/session/service";
import { getRedisSessionStore } from "@/server/session/store";
import type { Clock, SessionPurgeClient, SessionStore } from "@/server/session/types";
import { resolveRequestId } from "@/server/observability/context";
import { toLogErrorCode, toSafeErrorPayload } from "@/server/observability/errors";
import { logEvent } from "@/server/observability/logger";
import { safeRecordMetric } from "@/server/observability/metrics";
import {
  RateLimitRejectedError,
  RateLimitUnavailableError,
} from "@/server/rate-limit/errors";
import {
  MemoryRateLimitStore,
  RedisRateLimitStore,
  getSharedRedisRateLimitConnection,
  type RateLimitStore,
  type RedisRateLimitConnection,
} from "@/server/rate-limit/limiter";
import type { StagingStore } from "@/server/rate-limit/staging";
import {
  UNKNOWN_GROUP,
  UNVERIFIED_INGRESS,
  getProcessLocalKey,
  isConfiguredMaster,
  resolveGroup,
  type IngressIdentity,
} from "@/server/rate-limit/ip";
import {
  enforceRateLimit,
  ipRequestRuleForGroup,
  type RateLimitRuntime,
} from "@/server/rate-limit/service";

/** Injectable dependencies for offline tests and the HTTP adapter. */
export interface ContextInput {
  headers?: Headers;
  responseHeaders?: Headers;
  env?: ServerEnv;
  store?: SessionStore;
  clock?: Clock;
  purge?: SessionPurgeClient;
  rateLimitStore?: RateLimitStore;
  /** Injectable shared limiter connection provider for offline tests. */
  rateLimitConnectionProvider?: (url: string) => RedisRateLimitConnection;
  /** Injectable public job dependencies for offline tests. */
  jobClient?: JobControlClient;
  stagingStore?: StagingStore;
  /** Server-verified ingress. Never populated from request headers here. */
  ingress?: IngressIdentity;
}

export interface SessionRuntime {
  deps: SessionDeps;
}

export interface Context {
  headers: Headers;
  responseHeaders: Headers;
  requestId: string;
  /** Unverified unless a trusted server adapter explicitly supplies provenance. */
  ingress: IngressIdentity;
  /** Builds session dependencies on first use; no Redis client at context creation. */
  getSessionRuntime(): SessionRuntime;
  /** Builds rate-limit dependencies on first use. */
  getRateLimitRuntime(): RateLimitRuntime;
  /** Builds the signed internal job client on first use. */
  getJobClient(): JobControlClient;
  /** Builds the shared staging store on first use. */
  getStagingStore(): StagingStore;
}

export async function createTRPCContext(input: ContextInput = {}): Promise<Context> {
  const headers = input.headers ?? new Headers();
  const responseHeaders = input.responseHeaders ?? new Headers();
  let runtime: SessionRuntime | undefined;
  let rateRuntime: RateLimitRuntime | undefined;
  let jobClient: JobControlClient | undefined;
  let stagingStore: StagingStore | undefined;

  const requestId = resolveRequestId(headers.get("x-request-id"));

  return {
    headers,
    responseHeaders,
    requestId,
    ingress: input.ingress ?? UNVERIFIED_INGRESS,
    getSessionRuntime() {
      if (runtime === undefined) {
        const env = input.env ?? getServerEnv();
        const clock = input.clock ?? systemClock;
        runtime = {
          deps: {
            store:
              input.store ??
              getRedisSessionStore(env.redisUrl?.reveal() ?? null, clock),
            clock,
            cookieSecret: env.sessionCookieSecret?.reveal() ?? DEV_COOKIE_SIGNING_KEY,
            internalHmacSecret: env.internalHmacSecret?.reveal() ?? null,
            appEnv: env.appEnv,
            publicOrigin: env.publicOrigin,
            idleTtl: env.sessionIdleTtl,
            absoluteTtl: env.sessionAbsoluteTtl,
            purge: input.purge ?? new InternalSessionPurgeClient(),
            requestId,
          },
        };
      }
      return runtime;
    },
    getRateLimitRuntime() {
      if (rateRuntime === undefined) {
        const env = input.env ?? getServerEnv();
        const clock = input.clock ?? systemClock;
        let store = input.rateLimitStore;
        if (store === undefined) {
          if (env.redisUrl === null) {
            // Development without Redis: per-process in-memory counters.
            // Production always requires Redis and uses the atomic Lua path.
            store = new MemoryRateLimitStore(clock);
          } else {
            const url = env.redisUrl.reveal();
            const provider =
              input.rateLimitConnectionProvider ?? getSharedRedisRateLimitConnection;
            const connection = provider(url);
            store = new RedisRateLimitStore(async () => connection, clock);
          }
        }
        rateRuntime = { env, clock, store };
      }
      return rateRuntime;
    },
    getJobClient() {
      if (jobClient === undefined) {
        jobClient = input.jobClient ?? InternalAiClient.fromEnv();
      }
      return jobClient;
    },
    getStagingStore() {
      if (stagingStore === undefined) {
        if (input.stagingStore !== undefined) {
          stagingStore = input.stagingStore;
        } else {
          const env = input.env ?? getServerEnv();
          stagingStore = getSharedStagingStore(env.redisUrl?.reveal() ?? null);
        }
      }
      return stagingStore;
    },
  };
}

export type TRPCContext = Context;

const t = initTRPC.context<Context>().create({
  errorFormatter({ shape, error, ctx }) {
    const payload = toSafeErrorPayload(error.code, ctx?.requestId);
    logEvent("ERROR", "trpc.error", {
      requestId: payload.requestId,
      errorCode: toLogErrorCode(error.code),
    });
    const retryAfterSeconds = getRetryAfterSeconds(error.cause);
    // Code + request ID + bounded retry hint only: no message internals,
    // stack, path, hostname, body, or values.
    return {
      ...shape,
      message: safePublicErrorMessage(error.code),
      data: {
        code: payload.code,
        requestId: payload.requestId,
        ...(retryAfterSeconds === undefined ? {} : { retryAfterSeconds }),
      },
    };
  },
});

export const router = t.router;
export const publicProcedure = t.procedure;
export const createCallerFactory = t.createCallerFactory;

/** Per-IP short-window guard for public mutation paths only. */
export const rateLimitedProcedure = publicProcedure.use(async ({ ctx, next }) => {
  const runtime = ctx.getRateLimitRuntime();
  try {
    const now = runtime.clock.now();
    const group = resolveGroup(ctx.ingress, {
      trustProxy: runtime.env.rateLimitTrustProxy,
      trustedHops: runtime.env.rateLimitTrustedHops,
    });
    const configured = runtime.env.rateLimitIpHmacSecret?.reveal();
    if (group !== UNKNOWN_GROUP && !isConfiguredMaster(configured)) {
      // A real address requires an operator-generated master; never fall back
      // to a checked-in key on a header-derived path.
      throw new RateLimitUnavailableError();
    }
    const masterKey = configured ?? getProcessLocalKey();
    const rule = ipRequestRuleForGroup(group, masterKey, runtime.env, now);
    await enforceRateLimit(runtime, [rule]);
  } catch (error) {
    if (error instanceof RateLimitRejectedError) {
      safeRecordMetric("rate_limit_rejections_total", {
        scope: "ip-request",
        outcome: "limit",
      });
      throw mapPublicError(error);
    }
    if (error instanceof RateLimitUnavailableError) {
      safeRecordMetric("rate_limit_rejections_total", {
        scope: "ip-request",
        outcome: "unavailable",
      });
      throw mapPublicError(error);
    }
    throw error;
  }
  return next();
});

/** Map known failures from read-only job queries to stable safe public errors. */
export const jobQueryProcedure = publicProcedure.use(async ({ next }) => {
  const result = await next();
  if (!result.ok) throw mapPublicError(result.error);
  return result;
});

/**
 * Shared guard for every cookie-bearing mutation (RV41-SUG-003): request-window
 * rate limit, same-origin/CSRF check, and safe public error mapping.
 */
export const sameOriginMutationProcedure = rateLimitedProcedure.use(
  async ({ ctx, next }) => {
    const { deps } = ctx.getSessionRuntime();
    assertSameOrigin(ctx.headers, deps.publicOrigin);
    const result = await next();
    if (!result.ok) throw mapPublicError(result.error);
    return result;
  },
);

export { TRPCError };
