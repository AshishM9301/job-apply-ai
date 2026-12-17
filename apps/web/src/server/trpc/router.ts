import { z } from "zod";
import { APP_VERSION } from "@/lib/version";
import { readCookieHeader, SESSION_COOKIE_NAME, writeCookie } from "@/server/session/cookie";
import { deleteSession, ensureSession } from "@/server/session/service";
import { jobRouter } from "./job-router";
import { publicProcedure, router, sameOriginMutationProcedure } from "./init";

export const appRouter = router({
  system: router({
    health: publicProcedure.query(() => {
      return {
        status: "ok" as const,
        service: "web" as const,
        version: APP_VERSION,
      };
    }),
  }),

  session: router({
    /**
     * Deliberately a mutation: it creates/refreshes server state and sets the
     * signed cookie. GET/query procedures never write state.
     */
    ensure: sameOriginMutationProcedure.mutation(async ({ ctx }) => {
      const { deps } = ctx.getSessionRuntime();
      const result = await ensureSession(
        deps,
        readCookieHeader(ctx.headers, SESSION_COOKIE_NAME),
      );
      writeCookie(ctx.responseHeaders, result.cookie);
      return { expiresAt: new Date(result.identity.expiresAt * 1000).toISOString() };
    }),

    delete: sameOriginMutationProcedure
      .input(z.strictObject({ confirm: z.literal(true) }))
      .mutation(async ({ ctx }) => {
        const { deps } = ctx.getSessionRuntime();
        const result = await deleteSession(
          deps,
          readCookieHeader(ctx.headers, SESSION_COOKIE_NAME),
        );
        writeCookie(ctx.responseHeaders, result.cookie);
        return {
          status: result.status,
          ...(result.retryAfter === undefined ? {} : { retryAfter: result.retryAfter }),
        };
      }),
  }),

  job: jobRouter,
});

export type AppRouter = typeof appRouter;
