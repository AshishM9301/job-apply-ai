import { initTRPC, TRPCError } from "@trpc/server";
import { getServerEnv, type ServerEnv } from "@/server/config/env";
import { systemClock } from "@/server/session/clock";
import { DEV_COOKIE_SIGNING_KEY } from "@/server/session/crypto";
import { LocalNoopPurgeClient } from "@/server/session/purge";
import type { SessionDeps } from "@/server/session/service";
import { getRedisSessionStore } from "@/server/session/store";
import type { Clock, SessionPurgeClient, SessionStore } from "@/server/session/types";

/** Injectable dependencies for offline tests and the HTTP adapter. */
export interface ContextInput {
  headers?: Headers;
  responseHeaders?: Headers;
  env?: ServerEnv;
  store?: SessionStore;
  clock?: Clock;
  purge?: SessionPurgeClient;
}

export interface SessionRuntime {
  deps: SessionDeps;
}

export interface Context {
  headers: Headers;
  responseHeaders: Headers;
  /** Builds session dependencies on first use; no Redis client at context creation. */
  getSessionRuntime(): SessionRuntime;
}

export async function createTRPCContext(input: ContextInput = {}): Promise<Context> {
  const headers = input.headers ?? new Headers();
  const responseHeaders = input.responseHeaders ?? new Headers();
  let runtime: SessionRuntime | undefined;

  return {
    headers,
    responseHeaders,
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
            purge: input.purge ?? new LocalNoopPurgeClient(),
          },
        };
      }
      return runtime;
    },
  };
}

export type TRPCContext = Context;

const t = initTRPC.context<Context>().create({
  errorFormatter({ shape, error }) {
    const data = { ...shape.data };
    // Never return a stack trace, even in development.
    delete data.stack;
    return {
      ...shape,
      message:
        error.code === "INTERNAL_SERVER_ERROR"
          ? "Something went wrong."
          : shape.message,
      data,
    };
  },
});

export const router = t.router;
export const publicProcedure = t.procedure;
export const createCallerFactory = t.createCallerFactory;

export { TRPCError };
