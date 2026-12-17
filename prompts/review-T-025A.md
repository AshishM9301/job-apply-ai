# Independent review supplement — T-025 and T-025A

Complete the signed workflow check left `NOT RUN` in
[`RV-077`](../reports/reviews/RV-077.md). Read `AGENTS.md`, `REVIEW.md`, `prompts/task-025.md`,
`prompts/fix-T-025-01.md`, the T-025/T-025A implementation reports, and RV-076/RV-077.
RV-077 already gives independent browser and deterministic evidence for the current
test-only fix. If the reviewed implementation changes, identify the changed scope and
rerun the affected gates before giving a verdict.

1. Run the repository's `apps/web/src/server/jobs/jobs.redis.integration.ts` using the
   orchestration documented in the T-025/T-025A implementation reports. Record the cached
   image IDs and compare them with the local deployment. Use a separate internal Docker
   network with no published ports, ephemeral Redis with persistence disabled, a
   read-only source mount, and invocation-specific synthetic signing/session
   configuration. Set `APPLYSMART_RATE_LIMIT_SESSION_DAILY=2` on the isolated web
   service so the runner's third submission exercises the quota response. Do not
   change the owner stack or application default. Start the mock worker at the
   runner's phase handoff.
2. Independently verify session creation, signed admission, queued cancellation,
   same-key replay without double charge, changed-input conflict, worker completion,
   terminal stub result with zero model calls, bounded `429` retry metadata, and
   session deletion with job/session/admission/idempotency cleanup and denied subsequent
   access. Keep output to counts, statuses, and sanitized diagnostics. Clean up only
   invocation-owned containers, networks, and control files. Do not read or change
   operator credentials, touch the owner stack, pull images, or deploy.
3. Write a new report under `reports/reviews/` using the next unused RV number. Reference
   RV-077 without editing it. Record commands, results, artifact locations, cleanup,
   any unrun checks and why, and a PASS or FAIL verdict. Real-model quality is
   inapplicable to this mock workflow. If required evidence cannot be obtained, record
   it as `NOT RUN` and report the blocker; do not substitute Coder or Manager results
   for your own run.

Do not edit production code, planning files, or statuses. Stop after the report for
Manager consolidation.
