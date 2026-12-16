# syntax=docker/dockerfile:1
# Build context is the repository root.
# Base image pinned by digest; node:22-alpine contains Node 22.24.0, matching .node-version.
# Workspace packages imported by @applysmart/web. When apps/web adds another
# @applysmart/* dependency, copy its manifest here (deps) and its sources below
# (builder) in the same change.
#   - @applysmart/encryption

FROM node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS deps
ENV PNPM_HOME=/pnpm
ENV PATH=$PNPM_HOME:$PATH
RUN corepack enable
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/package.json
COPY packages/encryption/package.json packages/encryption/package.json
RUN pnpm install --frozen-lockfile --filter @applysmart/web...

FROM deps AS builder
COPY tsconfig.base.json ./
# Keep the workspace layout intact; do not copy tests, node_modules, or the repo root.
COPY packages/encryption/package.json packages/encryption/tsconfig.json packages/encryption/
COPY packages/encryption/src packages/encryption/src
COPY apps/web apps/web
RUN pnpm --filter @applysmart/web build

FROM node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS runner
ENV NODE_ENV=production
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
WORKDIR /app
COPY --from=builder --chown=node:node /app/apps/web/.next/standalone ./
COPY --from=builder --chown=node:node /app/apps/web/.next/static ./apps/web/.next/static
COPY --from=builder --chown=node:node /app/apps/web/public ./apps/web/public
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/health').then((r)=>{process.exit(r.ok?0:1)}).catch(()=>process.exit(1))"
CMD ["node", "apps/web/server.js"]
