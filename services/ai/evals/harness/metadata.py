"""Run metadata for evaluation reports (T-015).

Metadata carries dataset identity, strategy IDs, provider/model, settings, and
a timestamp. It never carries record text.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

PROVIDER = "mock"
MODEL = "mock-deterministic"
ENGINE = "none"
HARDWARE = "n/a"
SETTINGS: dict[str, object] = {"temperature": 0.0, "maxOutputTokens": 512, "timeoutMs": 5000}


@dataclass(frozen=True)
class DatasetIdentity:
    """Which dataset a run consumed.

    For limited runs, ``sha256`` stays the full-file hash while
    ``sha256Full``/``sha256Evaluated``/``limit`` record both identities; the
    baseline compares the evaluated hash.
    """

    datasetId: str
    version: str
    split: str
    sha256: str
    records: int
    sha256Full: str | None = None
    sha256Evaluated: str | None = None
    limit: int | None = None


@dataclass(frozen=True)
class RunMetadata:
    """Everything a reviewer needs to reproduce a run."""

    runId: str
    generatedAt: str
    provider: str
    model: str
    engine: str
    hardware: str
    dataset: DatasetIdentity
    strategies: tuple[str, ...]
    settings: dict[str, object]


def dataset_identity(
    dataset_id: str, version: str, split: str, payload: bytes, records: int
) -> DatasetIdentity:
    return DatasetIdentity(
        datasetId=dataset_id,
        version=version,
        split=split,
        sha256=hashlib.sha256(payload).hexdigest(),
        records=records,
    )


def build_metadata(dataset: DatasetIdentity, strategies: tuple[str, ...]) -> RunMetadata:
    return RunMetadata(
        runId=str(uuid.uuid4()),
        generatedAt=datetime.now(UTC).isoformat(),
        provider=PROVIDER,
        model=MODEL,
        engine=ENGINE,
        hardware=HARDWARE,
        dataset=dataset,
        strategies=strategies,
        settings=dict(SETTINGS),
    )
