/** Public job orchestration over T-024 signed admission and control plane (T-025). */

import {
  deriveIpBucket,
  getProcessLocalKey,
  isConfiguredMaster,
  resolveGroup,
  UNKNOWN_GROUP,
  type IngressIdentity,
} from "@/server/rate-limit/ip";
import { RateLimitUnavailableError } from "@/server/rate-limit/errors";
import {
  stageAdmission,
  type StagingStore,
} from "@/server/rate-limit/staging";
import { utcDayStart, type RateLimitRuntime } from "@/server/rate-limit/service";
import type { SessionDeps } from "@/server/session/service";
import { runWithPublicError } from "./errors";
import { hashJobInput, type JobCreateInput, type JobIdInput } from "./input";
import { requireActiveSession } from "./session";
import {
  toPublicJobResult,
  toPublicJobStatus,
} from "./views";
import type {
  JobControlClient,
  PublicJobCreated,
  PublicJobResult,
  PublicJobStatus,
} from "./types";

export interface JobBaseContext {
  session: SessionDeps;
  rateLimitRuntime: RateLimitRuntime;
  ingress: IngressIdentity;
  headers: Headers;
  requestId: string;
}

export interface JobClientContext extends JobBaseContext {
  client: JobControlClient;
}

export interface JobCreateContext extends JobClientContext {
  stagingStore: StagingStore;
}

/** Derive the same server-only daily IP bucket used by T-010/D-042. */
export function deriveJobIpBucket(
  runtime: RateLimitRuntime,
  ingress: IngressIdentity,
): string {
  const now = runtime.clock.now();
  const group = resolveGroup(ingress, {
    trustProxy: runtime.env.rateLimitTrustProxy,
    trustedHops: runtime.env.rateLimitTrustedHops,
  });
  const configured = runtime.env.rateLimitIpHmacSecret?.reveal();
  if (group !== UNKNOWN_GROUP && !isConfiguredMaster(configured)) {
    throw new RateLimitUnavailableError();
  }
  const masterKey = configured ?? getProcessLocalKey();
  return deriveIpBucket(masterKey, group, utcDayStart(now));
}

export async function createJob(
  input: JobCreateInput,
  ctx: JobCreateContext,
): Promise<PublicJobCreated> {
  return await runWithPublicError(async () => {
    const now = ctx.rateLimitRuntime.clock.now();
    const active = await requireActiveSession(ctx.session, ctx.headers, now);
    const ipBucket = deriveJobIpBucket(ctx.rateLimitRuntime, ctx.ingress);
    const digest = hashJobInput(input.tool, input.input);
    const staged = await stageAdmission(
      ctx.stagingStore,
      ctx.rateLimitRuntime.env,
      ctx.rateLimitRuntime.clock,
      {
        sessionId: active.sid,
        binding: active.binding,
        ipBucket,
        tool: input.tool,
        idempotencyKey: input.idempotencyKey,
        digest,
      },
    );
    const created = await ctx.client.submitJob(
      {
        schemaVersion: "1.0.0",
        handle: staged.handle,
        sessionBinding: active.binding,
        idempotencyKey: input.idempotencyKey,
        digest,
        tool: input.tool,
      },
      { requestId: ctx.requestId },
    );
    // The internal created envelope has no authoritative expiry; read it from
    // the status projection. A retry after any failure remains idempotent
    // because the AI admission layer keys exact replays by idempotency key.
    const status = await ctx.client.getJobStatus(active.binding, created.jobId, {
      requestId: ctx.requestId,
    });
    const view = toPublicJobStatus(status, created.jobId);
    return {
      jobId: view.jobId,
      status: view.status,
      expiresAt: view.expiresAt,
    };
  });
}

export async function getJobStatus(
  input: JobIdInput,
  ctx: JobClientContext,
): Promise<PublicJobStatus> {
  return await runWithPublicError(async () => {
    const now = ctx.rateLimitRuntime.clock.now();
    const active = await requireActiveSession(ctx.session, ctx.headers, now);
    const status = await ctx.client.getJobStatus(active.binding, input.jobId, {
      requestId: ctx.requestId,
    });
    return toPublicJobStatus(status, input.jobId);
  });
}

export async function getJobResult(
  input: JobIdInput,
  ctx: JobClientContext,
): Promise<PublicJobResult> {
  return await runWithPublicError(async () => {
    const now = ctx.rateLimitRuntime.clock.now();
    const active = await requireActiveSession(ctx.session, ctx.headers, now);
    const result = await ctx.client.getJobResult(active.binding, input.jobId, {
      requestId: ctx.requestId,
    });
    return toPublicJobResult(result, input.jobId);
  });
}

export async function cancelJob(
  input: JobIdInput,
  ctx: JobClientContext,
): Promise<PublicJobStatus> {
  return await runWithPublicError(async () => {
    const now = ctx.rateLimitRuntime.clock.now();
    const active = await requireActiveSession(ctx.session, ctx.headers, now);
    const status = await ctx.client.cancelJob(active.binding, input.jobId, {
      requestId: ctx.requestId,
    });
    return toPublicJobStatus(status, input.jobId);
  });
}
