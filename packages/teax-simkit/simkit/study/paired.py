"""Compare scalar outcomes on a common set of draws without dropping failures."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from numbers import Real
from typing import Any

from .identity import digest_of
from .query import CaseView
from .summary import aggregate


@dataclass(frozen=True)
class Outcome:
    """One draw. The key identifies the same common inputs on each side."""

    key: str
    passed: bool
    value: float | None


def _index(rows: Iterable[Outcome]) -> dict[str, Outcome]:
    result = {}
    for row in rows:
        if not isinstance(row.key, str) or not row.key.strip() or row.key in result:
            raise ValueError("expected unique nonempty draw keys")
        if type(row.passed) is not bool:
            raise ValueError("expected a boolean pass decision")
        value = row.value
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, Real):
                raise ValueError("expected a real value or None")
            value = float(value)
        result[row.key] = Outcome(row.key, row.passed, value)
    if not result:
        raise ValueError("expected at least one draw")
    return result


def _available(value: float | None) -> bool:
    return value is not None and math.isfinite(value)


def _partition(decisions: list[tuple[bool, bool]]) -> dict[str, int]:
    return {
        name: decisions.count(pair)
        for name, pair in (
            ("both", (True, True)),
            ("left_only", (True, False)),
            ("right_only", (False, True)),
            ("neither", (False, False)),
        )
    }


def _changes(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    return {
        "lower": sum(b < a for a, b in pairs),
        "equal": sum(b == a for a, b in pairs),
        "higher": sum(b > a for a, b in pairs),
        "left": aggregate([a for a, _ in pairs]),
        "right": aggregate([b for _, b in pairs]),
        # Finite endpoints can produce an infinite difference. Keep its sign
        # in the counts, and let aggregate report it separately.
        "right_minus_left": aggregate([b - a for a, b in pairs]),
    }


def compare(left: Iterable[Outcome], right: Iterable[Outcome]) -> dict[str, Any]:
    """Report pass transitions, availability and paired differences in original units."""
    a, b = _index(left), _index(right)
    if a.keys() != b.keys():
        raise ValueError("draw keys differ between designs")
    keys = sorted(a)
    pairs = [(a[key], b[key]) for key in keys]
    common = []
    passing = []
    for x, y in pairs:
        if _available(x.value) and _available(y.value):
            common.append((x.value, y.value))
            if x.passed and y.passed:
                passing.append((x.value, y.value))
    return {
        "format": "teax-paired/v1",
        "draws": len(keys),
        "keys_digest": digest_of(keys),
        "passes": _partition([(x.passed, y.passed) for x, y in pairs]),
        "finite": _partition(
            [(_available(x.value), _available(y.value)) for x, y in pairs]
        ),
        "left": aggregate([x.value for x, _ in pairs]),
        "right": aggregate([y.value for _, y in pairs]),
        "matched": _changes(common),
        "matched_passing": _changes(passing),
    }


def _canonical(inputs: dict[str, Any]) -> str:
    return json.dumps(inputs, sort_keys=True, separators=(",", ":"), allow_nan=False)


def compare_cases(
    left: Iterable[CaseView],
    right: Iterable[CaseView],
    *,
    output: str,
    design_inputs: Sequence[str] = (),
) -> dict[str, Any]:
    """Pair StudyQuery results by every input except named, fixed design settings.

    Completed cases pass on a satisfied headline or an unconstrained assessment.
    Retain any published scalar even if assessment failed.
    """
    if not isinstance(output, str) or not output.strip():
        raise ValueError("expected a scalar output name")
    if (
        isinstance(design_inputs, str)
        or not all(isinstance(x, str) and x.strip() for x in design_inputs)
        or len(set(design_inputs)) != len(design_inputs)
    ):
        raise ValueError("expected a sequence of distinct design input names")
    runs = list(left), list(right)
    identities = {row.executable_fingerprint for run in runs for row in run}
    if len(identities) != 1 or not next(iter(identities)):
        raise ValueError("expected one executable fingerprint")
    designs = []
    series = []
    for run in runs:
        settings = set()
        outcomes = []
        for row in run:
            if not set(design_inputs).issubset(row.inputs):
                raise ValueError("missing design input")
            settings.add(_canonical({name: row.inputs[name] for name in design_inputs}))
            key = _canonical(
                {k: v for k, v in row.inputs.items() if k not in design_inputs}
            )
            passed = row.state == "completed" and (
                row.headline == "satisfied"
                or (row.headline is None and row.disposition == "unconstrained")
            )
            outcomes.append(Outcome(key, passed, row.outputs.get(output)))
        if len(settings) != 1:
            raise ValueError("expected one fixed design per side")
        designs.append(json.loads(settings.pop()))
        series.append(outcomes)
    if not any(output in row.outputs for run in runs for row in run):
        raise ValueError(f"no case published output {output!r}")
    return {
        **compare(series[0], series[1]),
        "executable_fingerprint": identities.pop(),
        "output": output,
        "left_design": designs[0],
        "right_design": designs[1],
    }
