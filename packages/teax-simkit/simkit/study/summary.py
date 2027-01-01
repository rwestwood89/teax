"""Aggregate published scalar evidence once a CLI study has finished."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import numpy as np

from .compatibility import Compatibility
from .evidence_io import decode_evidence
from .identity import digest_of
from .store import StudyStore


def aggregate(values: Sequence[float | None]) -> dict[str, float | int | None]:
    """Retain nonfinite and missing counts separately from the finite distribution."""
    data = np.array([x for x in values if x is not None], dtype=float)
    usable = data[np.isfinite(data)]
    stats: dict[str, float | int | None] = {
        "count": len(usable),
        "missing": len(values) - len(data),
        "nonfinite": len(data) - len(usable),
        "mean": None,
        "p10": None,
        "p50": None,
        "p90": None,
    }
    if len(usable):
        with np.errstate(over="ignore", invalid="ignore"):
            percentiles = np.percentile(usable, [10, 50, 90], method="linear")
            mean = usable.mean()
        if not np.isfinite(mean) or not np.isfinite(percentiles).all():
            # Centered differences and the raw sum can both overflow even
            # though all percentiles and the mean lie inside the data range.
            scale = np.abs(usable).max()
            normalized = usable / scale
            mean = normalized.mean() * scale
            percentiles = (
                np.percentile(normalized, [10, 50, 90], method="linear") * scale
            )
        stats.update(
            mean=float(mean),
            p10=float(percentiles[0]),
            p50=float(percentiles[1]),
            p90=float(percentiles[2]),
        )
    return stats


def summarize_store(store: StudyStore, outputs: Sequence[str]) -> dict[str, Any]:
    """Include every committed case, even if execution or assessment failed."""
    identity = Compatibility.from_row(
        store.conn.execute("SELECT * FROM compatibility").fetchone()
    )
    rows = store.ordered_cases()
    headlines: Counter[str] = Counter()
    states: Counter[str] = Counter()
    columns: dict[str, list[float | None]] = {key: [] for key in outputs}
    satisfied: dict[str, list[float | None]] = {key: [] for key in outputs}
    series = []
    for row in rows:
        state, sha = row["state"], row["evidence_digest"]
        states[state] += 1
        series.append((row["candidate_id"], state, sha))
        if sha is None:
            if state != "execution_failed":
                raise ValueError("missing case evidence")
            headline = "no_evidence"
            fields = {}
        else:
            if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
                raise ValueError("invalid evidence digest")
            content = (store.artifacts_dir / f"{sha}.json").read_bytes()
            if hashlib.sha256(content).hexdigest() != sha:
                raise ValueError(
                    f"summary evidence digest mismatch for {row['candidate_id']}"
                )
            evidence = decode_evidence(json.loads(content))
            if (
                evidence["provenance"]["executable_fingerprint"]
                != identity.executable_fingerprint
            ):
                raise ValueError("summary execution identity mismatch")
            fields = evidence["outputs"]
            headline = evidence["responses"].get("headline", "unconstrained")
        headlines[headline] += 1
        for name, column in columns.items():
            column.append(fields.get(name))
            if state == "completed" and headline == "satisfied":
                satisfied[name].append(fields.get(name))
    rejected = store.conn.execute(
        "SELECT COUNT(*) FROM proposals WHERE valid=0"
    ).fetchone()[0]
    reports = len(rows) - headlines["unconstrained"] - headlines["no_evidence"]
    return {
        "format": "teax-study-summary/v1",
        "identity": asdict(identity),
        "cases_digest": digest_of(series),
        "cases": len(rows),
        "rejected_proposals": rejected,
        "states": dict(states),
        "headlines": dict(headlines),
        "reported_cases": reports,
        "violation_share": headlines["violated"] / len(rows) if reports else None,
        "completed_satisfied_outputs": {
            name: aggregate(data) for name, data in satisfied.items()
        },
        "outputs": {name: aggregate(data) for name, data in columns.items()},
    }


def write_summary(store: StudyStore, outputs: Sequence[str]) -> Path:
    report = summarize_store(store, outputs)
    content = json.dumps(report, allow_nan=False, sort_keys=True, indent=2) + "\n"
    target = store.db_path.with_name(store.db_path.name + ".summary.json")
    with NamedTemporaryFile(
        "w", dir=target.parent, delete=False, encoding="utf-8"
    ) as stream:
        staged = Path(stream.name)
        stream.write(content)
    staged.replace(target)
    return target
