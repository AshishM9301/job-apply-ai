import { z } from "zod";
import { APP_VERSION } from "@/lib/version";
import { readCookieHeader, SESSION_COOKIE_NAME, writeCookie } from "@/server/session/cookie";
import { assertSameOrigin } from "@/server/session/origin";
import { deleteSession, ensureSession } from "@/server/session/service";
import { publicProcedure, rateLimitedProcedure, router } from "./init";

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
    ensure: rateLimitedProcedure.mutation(async ({ ctx }) => {
      const { deps } = ctx.getSessionRuntime();
      assertSameOrigin(ctx.headers, deps.publicOrigin);
      const result = await ensureSession(
        deps,
        readCookieHeader(ctx.headers, SESSION_COOKIE_NAME),
      );
      writeCookie(ctx.responseHeaders, result.cookie);
      return { expiresAt: new Date(result.identity.expiresAt * 1000).toISOString() };
    }),

    delete: rateLimitedProcedure
      .input(z.strictObject({ confirm: z.literal(true) }))
      .mutation(async ({ ctx }) => {
        const { deps } = ctx.getSessionRuntime();
        assertSameOrigin(ctx.headers, deps.publicOrigin);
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
});

export type AppRouter = typeof appRouter;
