import { appRouter } from "./router";
import { createCallerFactory, createTRPCContext } from "./init";

const createCaller = createCallerFactory(appRouter);

export async function createServerCaller() {
  const context = await createTRPCContext();
  return createCaller(context);
}
