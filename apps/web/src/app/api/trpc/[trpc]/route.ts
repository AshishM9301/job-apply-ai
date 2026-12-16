import { fetchRequestHandler } from "@trpc/server/adapters/fetch";
import { appRouter } from "@/server/trpc/router";
import { createTRPCContext } from "@/server/trpc/init";
import { rateLimitResponseMeta } from "../response-meta";

function handler(req: Request) {
  return fetchRequestHandler({
    endpoint: "/api/trpc",
    req,
    router: appRouter,
    createContext: ({ resHeaders }) =>
      createTRPCContext({ headers: req.headers, responseHeaders: resHeaders }),
    responseMeta: ({ errors }) => rateLimitResponseMeta(errors),
  });
}

export { handler as GET, handler as POST };
