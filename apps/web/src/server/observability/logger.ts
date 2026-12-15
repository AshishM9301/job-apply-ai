/** Structured, allowlisted JSON logging. Server-only; no payload fields. */

import { countDroppedField } from "./metrics";
import {
  isErrorCode,
  isJobId,
  isLowerSnake,
  isNonNegativeNumber,
  isRequestId,
  isStatus,
} from "./redact";
import {
  ALLOWED_FIELD_KEYS,
  COUNT_KEYS,
  EVENT_NAMES,
  LOG_LEVELS,
  SERVICE,
  type Counts,
  type EventName,
  type LogFields,
  type LogLevel,
  type SafeLogEvent,
} from "./schema";

export type LogSink = (line: string) => void;

const LEVEL_ORDER: Record<LogLevel, number> = {
  DEBUG: 10,
  INFO: 20,
  WARNING: 30,
  ERROR: 40,
};

const defaultSink: LogSink = (line) => {
  console.log(line);
};

function activeLevel(): LogLevel {
  const candidate = process.env.APPLYSMART_LOG_LEVEL;
  return LOG_LEVELS.includes(candidate as LogLevel) ? (candidate as LogLevel) : "INFO";
}

/** LOG_LEVEL filters events only; it never widens the field allowlist. */
export function shouldLog(level: LogLevel): boolean {
  return LEVEL_ORDER[level] >= LEVEL_ORDER[activeLevel()];
}

function sanitizeCounts(value: unknown): Counts | "invalid" {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return "invalid";
  }
  const clean: Record<string, number> = {};
  for (const [key, count] of Object.entries(value)) {
    if (!(COUNT_KEYS as readonly string[]).includes(key)) {
      countDroppedField(SERVICE);
      continue;
    }
    if (!isNonNegativeNumber(count)) return "invalid";
    clean[key] = Math.floor(count);
  }
  return clean as Counts;
}

/** Drop unknown keys and replace invalid values; never echo either. */
export function buildEvent(
  level: LogLevel,
  event: EventName,
  fields: LogFields,
  ts: string = new Date().toISOString(),
): SafeLogEvent {
  const output: Record<string, unknown> = {
    ts,
    level,
    service: SERVICE,
    event,
  };
  for (const [key, value] of Object.entries(fields)) {
    if (!(ALLOWED_FIELD_KEYS as readonly string[]).includes(key)) {
      countDroppedField(SERVICE);
      continue;
    }
    if (value === undefined) continue;
    let accepted: unknown = "invalid";
    if (key === "requestId" && isRequestId(value)) accepted = value;
    else if (key === "jobId" && isJobId(value)) accepted = value;
    else if ((key === "tool" || key === "phase") && isLowerSnake(value)) {
      accepted = value;
    } else if (key === "status" && isStatus(value)) accepted = value;
    else if (key === "errorCode" && isErrorCode(value)) accepted = value;
    else if (key === "durationMs" && isNonNegativeNumber(value)) accepted = value;
    else if (key === "counts") accepted = sanitizeCounts(value);
    if (accepted === "invalid") countDroppedField(SERVICE);
    output[key] = accepted;
  }
  if (!EVENT_NAMES.includes(event)) {
    throw new Error("Unknown log event.");
  }
  return output as unknown as SafeLogEvent;
}

export function formatEvent(
  level: LogLevel,
  event: EventName,
  fields: LogFields,
  ts?: string,
): string {
  return JSON.stringify(buildEvent(level, event, fields, ts));
}

export function logEvent(
  level: LogLevel,
  event: EventName,
  fields: LogFields = {},
  sink: LogSink = defaultSink,
): void {
  if (!shouldLog(level)) return;
  sink(formatEvent(level, event, fields));
}
