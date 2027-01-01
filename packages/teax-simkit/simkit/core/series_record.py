"""Resume a deterministic fixed-step call from verified SQLite blocks."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import asdict, replace
from pathlib import Path
from types import MappingProxyType

import numpy as np

from .base import ModuleResult
from .series import Series, StepPlan, StepResult, StepState, _fields, run_steps

_SCHEMA = {
    "run": "CREATE TABLE run(identity TEXT NOT NULL, completed INTEGER NOT NULL)",
    "blocks": (
        "CREATE TABLE blocks(start INTEGER PRIMARY KEY, count INTEGER NOT NULL, "
        "payload BLOB NOT NULL, digest TEXT NOT NULL)"
    ),
}


def _identity(plan, implementation, samples, fixed, opening):
    source = {
        k: hashlib.sha256(
            np.asarray(samples[k].values, dtype="<f8").tobytes()
        ).hexdigest()
        for k in plan.samples
    }
    return json.dumps(
        {
            "format": 1,
            "plan": asdict(plan),
            "clock": asdict(opening.clock),
            "size": len(samples[plan.samples[0]].values),
            "source": source,
            "implementation": implementation,
            "fixed": fixed,
            "opening": dict(opening.values),
        },
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )


def _begin(db):
    db.execute("BEGIN IMMEDIATE")
    return db.execute("PRAGMA data_version").fetchone()[0]


def _open(db, identity):
    schema = dict(db.execute("SELECT name,sql FROM sqlite_master"))
    if not schema:
        for statement in _SCHEMA.values():
            db.execute(statement)
        db.execute("INSERT INTO run VALUES (?,0)", (identity,))
        return 0
    if schema != _SCHEMA:
        raise ValueError("unexpected fixed-step record schema")
    rows = db.execute("SELECT identity,completed FROM run").fetchall()
    if len(rows) != 1 or rows[0][0] != identity:
        raise ValueError("fixed-step record identity differs from the requested run")
    return rows[0][1]


def _digest(identity, start, count, payload):
    h = hashlib.sha256(identity.encode("utf8"))
    h.update(f":{start}:{count}:".encode("ascii"))
    h.update(payload)
    return h.hexdigest()


def _read(db, identity, size, traces):
    completed = _open(db, identity)
    start = 0
    for at, count, payload, digest in db.execute("SELECT * FROM blocks ORDER BY start"):
        if (
            at != start
            or type(count) is not int
            or not 0 < count <= size - start
            or not isinstance(payload, bytes)
            or len(payload) != 8 * len(traces) * count
            or digest != _digest(identity, start, count, payload)
        ):
            raise ValueError(f"invalid fixed-step block at offset {start}")
        rows = np.frombuffer(payload, dtype="<f8").reshape(len(traces), count)
        if not np.isfinite(rows).all():
            raise ValueError("nonfinite saved step")
        for dest, values in zip(traces.values(), rows, strict=True):
            dest.extend(values.tolist())
        start += count
    if type(completed) is not int or start != completed:
        raise ValueError("incomplete fixed-step record")
    return start


def run_recorded_steps(
    path: Path,
    plan: StepPlan,
    step: Callable[..., Mapping[str, float] | ModuleResult],
    samples: Mapping[str, Series],
    fixed: Mapping[str, float],
    initial: Mapping[str, float] | StepState,
    *,
    implementation: str,
    block_size: int,
) -> StepResult:
    """Run or continue the same full input. Only complete blocks survive interruption.

    Supply a stable identity for the implementation and its dependencies. The caller
    owns this identity. Use only deterministic, side-effect-free steps and a dedicated
    database. Reuse validates every saved block and the whole input, including the
    suffix. The next call may use a different block size. Totals span all intervals.
    """
    if not isinstance(plan, StepPlan) or not callable(step):
        raise TypeError("expected a step plan and callable")
    if not isinstance(implementation, str) or not implementation.strip():
        raise ValueError("supply a nonempty implementation identity")
    if type(block_size) is not int or block_size <= 0:
        raise ValueError("block_size must be a positive integer")
    if (
        not isinstance(samples, Mapping)
        or set(samples) != set(plan.samples)
        or not all(isinstance(v, Series) for v in samples.values())
    ):
        raise ValueError("sample fields differ from declaration")
    streams = dict(samples)
    first = streams[plan.samples[0]]
    size = len(first.values)
    clock = first.clock
    if clock.seconds != plan.seconds or any(
        v.clock != clock or len(v.values) != size for v in streams.values()
    ):
        raise ValueError("time series clocks or lengths disagree")
    if isinstance(initial, StepState):
        if initial.plan != plan or initial.clock != clock:
            raise ValueError("continuation requires the same plan and next interval")
        state = initial
    else:
        state = StepState(plan, clock, initial)
    constants = _fields(plan.fixed, fixed)
    identity = _identity(plan, implementation, streams, constants, state)
    traces: dict[str, list[float]] = {k: [] for k in plan.trace + plan.total}
    path = Path(path)
    if (
        str(path) == ":memory:"
        or path.is_symlink()
        or (path.exists() and not path.is_file())
    ):
        raise ValueError("expect a dedicated regular file")
    with closing(
        sqlite3.connect(path.absolute(), timeout=0, isolation_level=None)
    ) as db:
        version = _begin(db)
        start = _read(db, identity, size, traces)
        if start:
            state = StepState(
                plan,
                replace(clock, first=clock.first + start),
                {arg: traces[key][-1] for arg, key in plan.previous},
            )
        while start < size:
            count = min(block_size, size - start)
            block = {
                k: Series(state.clock, v.values[start : start + count])
                for k, v in streams.items()
            }
            result = run_steps(plan, step, block, constants, state)
            payload = b"".join(
                np.asarray(result.traces[k].values, dtype="<f8").tobytes()
                for k in traces
            )
            db.execute(
                "INSERT INTO blocks VALUES (?,?,?,?)",
                (start, count, payload, _digest(identity, start, count, payload)),
            )
            start += count
            db.execute("UPDATE run SET completed=?", (start,))
            db.commit()
            for k, values in traces.items():
                values.extend(result.traces[k].values)
            state = result.next_state
            if start < size and _begin(db) != version:
                raise ValueError("fixed-step record changed between blocks")
    return StepResult(
        MappingProxyType({k: Series(clock, v) for k, v in traces.items()}),
        MappingProxyType({k: math.fsum(traces[k]) for k in plan.total}),
        state,
    )
