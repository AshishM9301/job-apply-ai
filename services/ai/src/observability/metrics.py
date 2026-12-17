"""In-process metrics registry: fixed names, fixed label enums, no exporter."""

from copy import deepcopy
from typing import Any

LABELS: dict[str, dict[str, tuple[str, ...]]] = {
    "http_requests_total": {
        "service": ("web", "ai"),
        "route": (
            "health",
            "trpc",
            "internal_health",
            "internal_jobs",
            "metrics",
            "ready",
            "other",
        ),
        "status": ("2xx", "3xx", "4xx", "5xx"),
    },
    "http_request_duration_ms": {
        "service": ("web", "ai"),
        "route": (
            "health",
            "trpc",
            "internal_health",
            "internal_jobs",
            "metrics",
            "ready",
            "other",
        ),
    },
    "ai_calls_total": {
        "provider": ("mock", "ollama"),
        "outcome": ("ok", "timeout", "unavailable", "response_error"),
    },
    "ai_retries_total": {"provider": ("mock", "ollama")},
    "schema_failures_total": {"stage": ("parse", "validate", "repair")},
    "cleanup_keys_deleted_total": {
        "kind": ("job", "input", "result", "idem", "session_index"),
    },
    "cleanup_lag_ms": {},
    "queue_depth": {},
    "log_dropped_fields_total": {"service": ("web", "ai")},
}

KINDS = {
    "http_requests_total": "counter",
    "http_request_duration_ms": "histogram",
    "ai_calls_total": "counter",
    "ai_retries_total": "counter",
    "schema_failures_total": "counter",
    "cleanup_keys_deleted_total": "counter",
    "cleanup_lag_ms": "gauge",
    "queue_depth": "gauge",
    "log_dropped_fields_total": "counter",
}


class UnknownMetricError(Exception):
    """Raised for unknown metric names, label keys, or label values."""

    def __init__(self) -> None:
        super().__init__("Unknown metric name or label.")
        self.name = "UnknownMetricError"


_SAMPLES: dict[str, list[dict[str, Any]]] = {}


def _label_key(labels: dict[str, str]) -> str:
    return ",".join(f"{key}={labels[key]}" for key in sorted(labels))


def _validate(name: str, labels: dict[str, str]) -> str:
    expected = LABELS.get(name)
    if expected is None or set(labels) != set(expected):
        raise UnknownMetricError()
    for key, value in labels.items():
        if value not in expected[key]:
            raise UnknownMetricError()
    return name


def record_metric(name: str, labels: dict[str, str], value: float = 1) -> None:
    """Strict API used by tests; never records a bad name or label."""
    metric = _validate(name, labels)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise UnknownMetricError()
    key = _label_key(labels)
    entries = _SAMPLES.setdefault(metric, [])
    existing = next((entry for entry in entries if _label_key(entry["labels"]) == key), None)
    if existing is None:
        entries.append({"labels": dict(labels), "count": 1, "sum": value})
    else:
        existing["count"] += 1
        existing["sum"] += value


def _record_drop(service: str) -> None:
    record_metric("log_dropped_fields_total", {"service": service}, 1)


def safe_record_metric(name: str, labels: dict[str, str], value: float = 1) -> None:
    """Runtime API: ignore bad labels/names, count the drop, never serialize them."""
    try:
        record_metric(name, labels, value)
    except UnknownMetricError:
        service = labels.get("service")
        _record_drop(service if service in ("web", "ai") else "ai")


def count_dropped_field(service: str) -> None:
    _record_drop(service)


def snapshot() -> dict[str, Any]:
    return deepcopy(
        {
            name: [
                {**entry, "kind": KINDS[name], "labels": dict(entry["labels"])}
                for entry in entries
            ]
            for name, entries in _SAMPLES.items()
        }
    )


def reset_metrics() -> None:
    """Test hook: clear all in-process samples."""
    _SAMPLES.clear()
