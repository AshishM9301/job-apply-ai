import { appRouter } from "./router";
import { createCallerFactory, createTRPCContext, type ContextInput } from "./init";

const createCaller = createCallerFactory(appRouter);

/** Server-side caller; tests inject headers, store, clock, and purge seam. */
export async function createServerCaller(options: ContextInput = {}) {
  const context = await createTRPCContext(options);
  return createCaller(context);
}
