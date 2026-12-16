/** In-process metrics registry: fixed names, fixed label enums, no exporter. */

export type MetricName =
  | "http_requests_total"
  | "http_request_duration_ms"
  | "ai_calls_total"
  | "ai_retries_total"
  | "schema_failures_total"
  | "cleanup_keys_deleted_total"
  | "cleanup_lag_ms"
  | "queue_depth"
  | "log_dropped_fields_total"
  | "rate_limit_rejections_total";

export type MetricKind = "counter" | "histogram" | "gauge";

const LABELS: Record<MetricName, Record<string, readonly string[]>> = {
  http_requests_total: {
    service: ["web", "ai"],
    route: ["health", "trpc", "internal_health", "ready", "other"],
    status: ["2xx", "3xx", "4xx", "5xx"],
  },
  http_request_duration_ms: {
    service: ["web", "ai"],
    route: ["health", "trpc", "internal_health", "ready", "other"],
  },
  ai_calls_total: {
    provider: ["mock", "ollama"],
    outcome: ["ok", "timeout", "unavailable", "response_error"],
  },
  ai_retries_total: { provider: ["mock", "ollama"] },
  schema_failures_total: { stage: ["parse", "validate", "repair"] },
  cleanup_keys_deleted_total: {
    kind: ["job", "input", "result", "idem", "session_index"],
  },
  cleanup_lag_ms: {},
  queue_depth: {},
  log_dropped_fields_total: { service: ["web", "ai"] },
  rate_limit_rejections_total: {
    scope: ["ip-request", "ip-daily", "session-daily", "global-daily"],
    outcome: ["limit", "unavailable"],
  },
};

const KINDS: Record<MetricName, MetricKind> = {
  http_requests_total: "counter",
  http_request_duration_ms: "histogram",
  ai_calls_total: "counter",
  ai_retries_total: "counter",
  schema_failures_total: "counter",
  cleanup_keys_deleted_total: "counter",
  cleanup_lag_ms: "gauge",
  queue_depth: "gauge",
  log_dropped_fields_total: "counter",
  rate_limit_rejections_total: "counter",
};

export class UnknownMetricError extends Error {
  constructor() {
    super("Unknown metric name or label.");
    this.name = "UnknownMetricError";
  }
}

interface Sample {
  count: number;
  sum: number;
  labels: Record<string, string>;
}

const samples = new Map<MetricName, Sample[]>();

function labelKey(labels: Record<string, string>): string {
  return Object.keys(labels)
    .sort()
    .map((key) => `${key}=${labels[key] ?? ""}`)
    .join(",");
}

function validate(name: string, labels: Record<string, string>): MetricName {
  if (!(name in LABELS)) throw new UnknownMetricError();
  const metric = name as MetricName;
  const expected = LABELS[metric];
  const keys = Object.keys(labels).sort();
  if (keys.join(",") !== Object.keys(expected).sort().join(",")) {
    throw new UnknownMetricError();
  }
  for (const key of keys) {
    const allowed = expected[key];
    const value = labels[key];
    if (allowed === undefined || value === undefined || !allowed.includes(value)) {
      throw new UnknownMetricError();
    }
  }
  return metric;
}

/** Strict API used by tests; throws on unknown names, labels, or label values. */
export function recordMetric(
  name: string,
  labels: Record<string, string>,
  value: number = 1,
): void {
  const metric = validate(name, labels);
  if (!Number.isFinite(value) || value < 0) throw new UnknownMetricError();
  const key = labelKey(labels);
  const list = samples.get(metric) ?? [];
  const existing = list.find((sample) => labelKey(sample.labels) === key);
  if (existing === undefined) {
    list.push({ count: 1, sum: value, labels: { ...labels } });
  } else {
    existing.count += 1;
    existing.sum += value;
  }
  samples.set(metric, list);
}

function recordDrop(service: "web" | "ai"): void {
  recordMetric("log_dropped_fields_total", { service }, 1);
}

/** Runtime API: ignore bad labels/names, count the drop, never serialize them. */
export function safeRecordMetric(
  name: string,
  labels: Record<string, string>,
  value: number = 1,
): void {
  try {
    recordMetric(name, labels, value);
  } catch {
    const service = labels.service === "ai" ? "ai" : "web";
    recordDrop(service);
  }
}

export function countDroppedField(service: "web" | "ai"): void {
  recordDrop(service);
}

export function snapshot(): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  for (const [name, list] of samples) {
    result[name] = list.map((sample) => ({
      labels: { ...sample.labels },
      count: sample.count,
      sum: sample.sum,
      kind: KINDS[name],
    }));
  }
  return JSON.parse(JSON.stringify(result)) as Record<string, unknown>;
}

/** Test hook: clears all in-process samples. */
export function resetMetrics(): void {
  samples.clear();
}
