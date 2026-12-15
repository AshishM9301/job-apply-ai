"""Structured JSON logging with a fixed field allowlist (T-012)."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from observability.metrics import count_dropped_field
from observability.redact import (
    ALLOWED_FIELDS,
    COUNT_KEYS,
    EVENT_NAMES,
    LOG_LEVELS,
    active_level,
    is_error_code,
    is_job_id,
    is_lower_snake,
    is_non_negative_number,
    is_request_id,
    is_status,
)

SERVICE = "ai"
_LEVEL_ORDER = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}
_OBS_LOGGER = logging.getLogger("applysmart.ai.observability")


class JsonFormatter(logging.Formatter):
    """Emit exactly one JSON object per record; no message or exception text."""

    def format(self, record: logging.LogRecord) -> str:
        event = getattr(record, "obs", None)
        if not isinstance(event, dict):
            event = {
                "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "level": record.levelname,
                "service": SERVICE,
                "event": "config.invalid",
            }
        return json.dumps(event, sort_keys=True, separators=(",", ":"))


def configure_logging(level: str | None = None) -> None:
    """Attach the JSON handler once; no file, network, or external handler."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    _OBS_LOGGER.handlers.clear()
    _OBS_LOGGER.addHandler(handler)
    _OBS_LOGGER.setLevel(getattr(logging, (level or active_level()).upper(), logging.INFO))
    _OBS_LOGGER.propagate = False


def should_log(level: str) -> bool:
    return _LEVEL_ORDER.get(level, 20) >= _LEVEL_ORDER.get(active_level(), 20)


def _sanitize_counts(value: Any) -> dict[str, int] | str:
    if not isinstance(value, dict):
        return "invalid"
    clean: dict[str, int] = {}
    for key, count in value.items():
        if key not in COUNT_KEYS:
            count_dropped_field(SERVICE)
            continue
        if not is_non_negative_number(count):
            return "invalid"
        clean[key] = int(count)
    return clean


def _validate_field(key: str, value: Any) -> Any:
    if key == "requestId" and is_request_id(value):
        return value
    if key == "jobId" and is_job_id(value):
        return value
    if key in ("tool", "phase") and is_lower_snake(value):
        return value
    if key == "status" and is_status(value):
        return value
    if key == "errorCode" and is_error_code(value):
        return value
    if key == "durationMs" and is_non_negative_number(value):
        return value
    if key == "counts":
        return _sanitize_counts(value)
    return "invalid"


def build_event(
    level: str,
    event: str,
    fields: dict[str, Any] | None = None,
    *,
    ts: str | None = None,
) -> dict[str, Any]:
    """Build an allowlisted event, dropping unknown keys and invalid values."""
    if level not in LOG_LEVELS or event not in EVENT_NAMES:
        raise ValueError("Unknown log level or event.")
    output: dict[str, Any] = {
        "ts": ts or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "level": level,
        "service": SERVICE,
        "event": event,
    }
    for key, value in (fields or {}).items():
        if key not in ALLOWED_FIELDS:
            count_dropped_field(SERVICE)
            continue
        accepted = _validate_field(key, value)
        if accepted == "invalid":
            count_dropped_field(SERVICE)
        output[key] = accepted
    return output


def format_event(
    level: str,
    event: str,
    fields: dict[str, Any] | None = None,
    *,
    ts: str | None = None,
) -> str:
    return json.dumps(
        build_event(level, event, fields, ts=ts), sort_keys=True, separators=(",", ":")
    )


def log_event(level: str, event: str, fields: dict[str, Any] | None = None) -> None:
    """Emit one structured event; content fields are structurally impossible."""
    if not should_log(level):
        return
    payload = build_event(level, event, fields)
    _OBS_LOGGER.log(
        getattr(logging, level, logging.INFO),
        "",
        extra={"obs": payload},
    )


def event_from_record(record: logging.LogRecord) -> dict[str, Any] | None:
    """Expose the structured payload for tests without reading free-form text."""
    payload = getattr(record, "obs", None)
    return payload if isinstance(payload, dict) else None
