import { z } from "zod";
import { parseDuration, parsePositiveInt } from "./parsers";

/**
 * Server-only environment contract for the web app.
 *
 * Reads exactly the variable names documented in `.env.example`. Unknown
 * variables are ignored (AI-only and unrelated variables may be present in a
 * shared environment); the AI service rejects unknown APPLYSMART_AI_* names.
 *
 * Never import this module from a client component.
 */

export const REDACTED = "[REDACTED]";
export const RATE_LIMIT_SESSION_DAILY_MAX = 10_000;

/** Wrapper whose string forms are always redacted. Call reveal() to use it. */
export class Redacted {
  readonly #value: string;

  constructor(value: string) {
    this.#value = value;
  }

  reveal(): string {
    return this.#value;
  }

  toString(): string {
    return REDACTED;
  }

  toJSON(): string {
    return REDACTED;
  }
}

export class ConfigurationError extends Error {
  readonly variables: string[];

  constructor(variables: string[]) {
    super(`Invalid configuration for variable(s): ${variables.join(", ")}`);
    this.name = "ConfigurationError";
    this.variables = variables;
  }
}

export type AppEnv = "development" | "test" | "production";
export type LogLevel = "DEBUG" | "INFO" | "WARNING" | "ERROR";

export interface ServerEnv {
  appEnv: AppEnv;
  logLevel: LogLevel;
  publicOrigin: string | null;
  redisUrl: Redacted | null;
  sessionCookieSecret: Redacted | null;
  internalHmacSecret: Redacted | null;
  sessionIdleTtl: number;
  sessionAbsoluteTtl: number;
  resultRetention: number;
  rateLimitSessionDaily: number;
}

export const WEB_ENV_NAMES = [
  "APPLYSMART_APP_ENV",
  "APPLYSMART_LOG_LEVEL",
  "APPLYSMART_REDIS_URL",
  "APPLYSMART_INTERNAL_HMAC_SECRET",
  "APPLYSMART_RESULT_RETENTION",
  "APPLYSMART_PUBLIC_ORIGIN",
  "APPLYSMART_SESSION_COOKIE_SECRET",
  "APPLYSMART_SESSION_IDLE_TTL",
  "APPLYSMART_SESSION_ABSOLUTE_TTL",
  "APPLYSMART_RATE_LIMIT_SESSION_DAILY",
] as const;

const PRODUCTION_REQUIRED = [
  "APPLYSMART_PUBLIC_ORIGIN",
  "APPLYSMART_REDIS_URL",
  "APPLYSMART_SESSION_COOKIE_SECRET",
  "APPLYSMART_INTERNAL_HMAC_SECRET",
] as const;

function isEmpty(value: unknown): boolean {
  return typeof value === "string" && value.trim() === "";
}

const optionalString = z.preprocess(
  (value) => (isEmpty(value) ? undefined : value),
  z.string().optional(),
);

const optionalSecret = optionalString.refine(
  (value) => value === undefined || value.length >= 32,
  { message: "must be at least 32 characters" },
);

function isRedisUrl(value: string): boolean {
  try {
    const parsed = new URL(value);
    return parsed.protocol === "redis:" || parsed.protocol === "rediss:";
  } catch {
    return false;
  }
}

const optionalRedisUrl = optionalString.refine(
  (value) => value === undefined || isRedisUrl(value),
  { message: "must be a redis:// or rediss:// URL" },
);

function isAbsoluteHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

const optionalUrl = optionalString.refine(
  (value) => value === undefined || isAbsoluteHttpUrl(value),
  { message: "must be an absolute http(s) URL" },
);

const durationKeys = [
  "APPLYSMART_RESULT_RETENTION",
  "APPLYSMART_SESSION_IDLE_TTL",
  "APPLYSMART_SESSION_ABSOLUTE_TTL",
] as const;

const rawSchema = z
  .object({
    APPLYSMART_APP_ENV: z.preprocess(
      (value) => (isEmpty(value) ? undefined : value),
      z.enum(["development", "test", "production"]).default("development"),
    ),
    APPLYSMART_LOG_LEVEL: z.preprocess(
      (value) => (isEmpty(value) ? undefined : value),
      z.enum(["DEBUG", "INFO", "WARNING", "ERROR"]).default("INFO"),
    ),
    APPLYSMART_REDIS_URL: optionalRedisUrl,
    APPLYSMART_INTERNAL_HMAC_SECRET: optionalSecret,
    APPLYSMART_RESULT_RETENTION: optionalString,
    APPLYSMART_PUBLIC_ORIGIN: optionalUrl,
    APPLYSMART_SESSION_COOKIE_SECRET: optionalSecret,
    APPLYSMART_SESSION_IDLE_TTL: optionalString,
    APPLYSMART_SESSION_ABSOLUTE_TTL: optionalString,
    APPLYSMART_RATE_LIMIT_SESSION_DAILY: optionalString,
  })
  .superRefine((raw, ctx) => {
    if (raw.APPLYSMART_APP_ENV === "production") {
      for (const name of PRODUCTION_REQUIRED) {
        if (raw[name] === undefined) {
          ctx.addIssue({ code: "custom", path: [name], message: "required in production" });
        }
      }
    }
    for (const key of durationKeys) {
      const value = raw[key];
      if (value === undefined) continue;
      try {
        parseDuration(value);
      } catch (error) {
        ctx.addIssue({ code: "custom", path: [key], message: (error as Error).message });
      }
    }
    const daily = raw.APPLYSMART_RATE_LIMIT_SESSION_DAILY;
    if (daily !== undefined) {
      try {
        parsePositiveInt(daily, RATE_LIMIT_SESSION_DAILY_MAX);
      } catch (error) {
        ctx.addIssue({
          code: "custom",
          path: ["APPLYSMART_RATE_LIMIT_SESSION_DAILY"],
          message: (error as Error).message,
        });
      }
    }
  })
  .transform((raw): ServerEnv => {
    const secret = (value: string | undefined) =>
      value === undefined ? null : new Redacted(value);
    const duration = (value: string | undefined, fallback: number) =>
      value === undefined ? fallback : parseDuration(value);
    return {
      appEnv: raw.APPLYSMART_APP_ENV,
      logLevel: raw.APPLYSMART_LOG_LEVEL,
      publicOrigin: raw.APPLYSMART_PUBLIC_ORIGIN ?? null,
      redisUrl: secret(raw.APPLYSMART_REDIS_URL),
      sessionCookieSecret: secret(raw.APPLYSMART_SESSION_COOKIE_SECRET),
      internalHmacSecret: secret(raw.APPLYSMART_INTERNAL_HMAC_SECRET),
      sessionIdleTtl: duration(raw.APPLYSMART_SESSION_IDLE_TTL, 12 * 3600),
      sessionAbsoluteTtl: duration(raw.APPLYSMART_SESSION_ABSOLUTE_TTL, 24 * 3600),
      resultRetention: duration(raw.APPLYSMART_RESULT_RETENTION, 30 * 60),
      rateLimitSessionDaily: raw.APPLYSMART_RATE_LIMIT_SESSION_DAILY
        ? parsePositiveInt(
            raw.APPLYSMART_RATE_LIMIT_SESSION_DAILY,
            RATE_LIMIT_SESSION_DAILY_MAX,
          )
        : 20,
    };
  });

function toConfigurationError(error: z.ZodError): ConfigurationError {
  const variables = [
    ...new Set(error.issues.map((issue) => String(issue.path[0] ?? "unknown"))),
  ].sort();
  return new ConfigurationError(variables);
}

/** Parse an environment object; never echoes values in the thrown error. */
export function parseServerEnv(source: Record<string, string | undefined>): ServerEnv {
  const result = rawSchema.safeParse(source);
  if (!result.success) {
    throw toConfigurationError(result.error);
  }
  return result.data;
}

let cached: ServerEnv | undefined;

export function getServerEnv(): ServerEnv {
  cached ??= parseServerEnv(process.env);
  return cached;
}

/** Test hook: clears the cached configuration. */
export function resetServerEnv(): void {
  cached = undefined;
}

/**
 * Strip URL userinfo (credentials) before anything is logged. Returns the
 * scheme, host, port, and path only.
 */
export function sanitizeUrl(value: string): string {
  const parsed = new URL(value);
  return `${parsed.protocol}//${parsed.host}${parsed.pathname}`;
}

/** Names (never values) of production-required variables that are unset. */
export function missingProductionRequired(env: ServerEnv): string[] {
  const missing: string[] = [];
  if (env.publicOrigin === null) missing.push("APPLYSMART_PUBLIC_ORIGIN");
  if (env.redisUrl === null) missing.push("APPLYSMART_REDIS_URL");
  if (env.sessionCookieSecret === null) missing.push("APPLYSMART_SESSION_COOKIE_SECRET");
  if (env.internalHmacSecret === null) missing.push("APPLYSMART_INTERNAL_HMAC_SECRET");
  return missing;
}

/** Redacted, loggable view: no secret values and no URL userinfo. */
export function toSafeSummary(env: ServerEnv): Record<string, string | number | null> {
  return {
    app_env: env.appEnv,
    log_level: env.logLevel,
    public_origin: env.publicOrigin === null ? null : sanitizeUrl(env.publicOrigin),
    redis_url: env.redisUrl === null ? null : REDACTED,
    session_cookie_secret: env.sessionCookieSecret === null ? null : REDACTED,
    internal_hmac_secret: env.internalHmacSecret === null ? null : REDACTED,
    session_idle_ttl: env.sessionIdleTtl,
    session_absolute_ttl: env.sessionAbsoluteTtl,
    result_retention: env.resultRetention,
    rate_limit_session_daily: env.rateLimitSessionDaily,
    missing_production_required: missingProductionRequired(env).join(","),
  };
}
