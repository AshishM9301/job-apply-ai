import { initTRPC, TRPCError } from "@trpc/server";

export async function createTRPCContext() {
  return {};
}

export type Context = Awaited<ReturnType<typeof createTRPCContext>>;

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
