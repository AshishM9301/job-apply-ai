/** Public job tRPC procedures (T-025). */

import { runWithPublicError } from "@/server/jobs/errors";
import { jobCreateInputSchema, jobIdInputSchema } from "@/server/jobs/input";
import {
  cancelJob,
  createJob,
  getJobResult,
  getJobStatus,
  type JobBaseContext,
  type JobClientContext,
  type JobCreateContext,
} from "@/server/jobs/service";
import { jobQueryProcedure, router, sameOriginMutationProcedure, type Context } from "./init";

function baseContext(ctx: Context): JobBaseContext {
  return {
    session: ctx.getSessionRuntime().deps,
    rateLimitRuntime: ctx.getRateLimitRuntime(),
    ingress: ctx.ingress,
    headers: ctx.headers,
    requestId: ctx.requestId,
  };
}

function clientContext(ctx: Context): JobClientContext {
  return { ...baseContext(ctx), client: ctx.getJobClient() };
}

function createContext(ctx: Context): JobCreateContext {
  return { ...clientContext(ctx), stagingStore: ctx.getStagingStore() };
}

export const jobRouter = router({
  create: sameOriginMutationProcedure
    .input(jobCreateInputSchema)
    .mutation(({ ctx, input }) =>
      runWithPublicError(async () => createJob(input, createContext(ctx))),
    ),

  status: jobQueryProcedure
    .input(jobIdInputSchema)
    .query(({ ctx, input }) =>
      runWithPublicError(async () => getJobStatus(input, clientContext(ctx))),
    ),

  result: jobQueryProcedure
    .input(jobIdInputSchema)
    .query(({ ctx, input }) =>
      runWithPublicError(async () => getJobResult(input, clientContext(ctx))),
    ),

  cancel: sameOriginMutationProcedure
    .input(jobIdInputSchema)
    .mutation(({ ctx, input }) =>
      runWithPublicError(async () => cancelJob(input, clientContext(ctx))),
    ),
});
