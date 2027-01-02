"""Compare paired designs across required histories within each uncertain draw."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from .identity import digest_of
from .paired import Outcome, _index, _partition
from .summary import aggregate


@dataclass(frozen=True)
class DrawPair:
    """Two sets of outcomes for one draw. Each Outcome key names a history."""

    key: str
    left: Iterable[Outcome]
    right: Iterable[Outcome]


def _axis(names: Iterable[str]) -> list[str]:
    if isinstance(names, (str, bytes)):
        raise TypeError("expected individual draw or history keys")
    keys = list(names)
    if (
        not keys
        or not all(isinstance(k, str) and k.strip() for k in keys)
        or len(keys) != len(set(keys))
    ):
        raise ValueError("expected distinct, nonempty draw or history keys")
    return sorted(keys)


def _direction(low: float, high: float) -> str:
    if high < 0:
        return "lower"
    if low > 0:
        return "higher"
    if high == low:
        return "equal"
    if high == 0:
        return "never_higher"
    if low == 0:
        return "never_lower"
    return "crosses_zero"


def _describe(rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts = dict.fromkeys(
        ("lower", "higher", "equal", "never_higher", "never_lower", "crosses_zero"), 0
    )
    for row in rows:
        counts[_direction(row["minimum"]["delta"], row["maximum"]["delta"])] += 1
    return {
        "direction": counts,
        "minimum": aggregate([r["minimum"]["delta"] for r in rows]),
        "maximum": aggregate([r["maximum"]["delta"] for r in rows]),
    }


def compare_histories(
    pairs: Iterable[DrawPair],
    *,
    expected_draws: Iterable[str],
    histories: Iterable[str],
) -> dict[str, Any]:
    """Subtract within history, then summarize the extremes across draws.

    Require the full declared grid on both sides. A design passes a draw
    only if every history passes. A missing or nonfinite difference makes
    both extremes unavailable without changing the pass decision.
    """
    draws, axis = _axis(expected_draws), _axis(histories)
    remaining = set(draws)
    records: dict[str, dict[str, Any]] = {}
    by_history = {h: {"passes": _partition([]), "unavailable": 0} for h in axis}
    for pair in pairs:
        if not isinstance(pair.key, str) or pair.key not in remaining:
            raise ValueError("unexpected or repeated draw key")
        remaining.remove(pair.key)
        a, b = _index(pair.left), _index(pair.right)
        if sorted(a) != axis or a.keys() != b.keys():
            raise ValueError(
                f"expected every history on both sides for draw {pair.key!r}"
            )
        missing = {}
        low = high = None
        for h in axis:
            x, y = a[h], b[h]
            group = by_history[h]
            bucket = (
                ("both" if y.passed else "left_only")
                if x.passed
                else ("right_only" if y.passed else "neither")
            )
            group["passes"][bucket] += 1
            left, right = x.value, y.value
            if left is None or right is None:
                missing[h] = "missing"
            elif not (math.isfinite(left) and math.isfinite(right)):
                missing[h] = "nonfinite"
            elif not math.isfinite(delta := right - left):
                missing[h] = "overflow"
            else:
                # Traversal in key order retains the first history in a tie.
                item = {"history": h, "left": left, "right": right, "delta": delta}
                if low is None or delta < low["delta"]:
                    low = item
                if high is None or delta > high["delta"]:
                    high = item
                continue
            group["unavailable"] += 1
        records[pair.key] = {
            "draw": pair.key,
            "left_failures": [h for h in axis if not a[h].passed],
            "right_failures": [h for h in axis if not b[h].passed],
            "unavailable": missing,
            "minimum": None if missing else low,
            "maximum": None if missing else high,
        }
    if remaining:
        raise ValueError("missing expected draws")
    ordered = [records[k] for k in draws]
    decisions = [
        (not row["left_failures"], not row["right_failures"]) for row in ordered
    ]
    complete = [row for row in ordered if not row["unavailable"]]
    passing = [
        row
        for row in complete
        if not row["left_failures"] and not row["right_failures"]
    ]
    return {
        "format": "teax-paired-histories/v1",
        "keys_digest": digest_of([draws, axis]),
        "draws": len(draws),
        "histories": axis,
        "passes": _partition(decisions),
        "incomplete": len(ordered) - len(complete),
        "complete": _describe(complete),
        "complete_passing": _describe(passing),
        "records": ordered,
        "by_history": by_history,
    }
