import { publicProcedure, router } from "./init";
import { APP_VERSION } from "@/lib/version";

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
});

export type AppRouter = typeof appRouter;
