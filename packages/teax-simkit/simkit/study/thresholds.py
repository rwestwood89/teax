"""Find a common threshold across designs on explicitly paired draws."""

from __future__ import annotations

import heapq
import itertools
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from .identity import digest_of


def _keys(keys: Iterable[str], *, empty: bool = False) -> list[str]:
    if isinstance(keys, (str, bytes)):
        raise TypeError("supply individual keys")
    names = list(keys)
    if (
        (not names and not empty)
        or any(not isinstance(s, str) or not s.strip() for s in names)
        or len(names) != len(set(names))
    ):
        raise ValueError("expected distinct nonblank keys")
    return sorted(names)


def _select(
    costs: Mapping[str, int | None], required: int, keep: list[str]
) -> dict[str, Any]:
    ranked = sorted(value for value in costs.values() if value is not None)
    threshold = None
    below: list[str] = []
    boundary: list[str] = []
    covered: list[str] = []
    retained = [costs[name] for name in keep]
    if len(ranked) >= required and None not in retained:
        threshold = max(
            ranked[required - 1], max((v for v in retained if v is not None), default=0)
        )
        for name in sorted(costs):
            cost = costs[name]
            if cost is None or cost > threshold:
                continue
            covered.append(name)
            if cost == threshold:
                boundary.append(name)
            else:
                below.append(name)
    return {
        "threshold": threshold,
        "eligible": len(ranked),
        "below": below,
        "boundary": boundary,
        "covered": covered,
    }


def _prepare(
    designs: Mapping[str, Mapping[str, int | None]],
    expected_draws: Iterable[str],
    required: int,
    retain: Iterable[str],
) -> tuple[
    list[str], list[str], dict[str, dict[str, int | None]], dict[str, list[str]]
]:
    draws = _keys(expected_draws)
    keep = _keys(retain, empty=True)
    if not set(keep) <= set(draws):
        raise ValueError("unknown retained draw")
    if type(required) is not int or not 1 <= required <= len(draws):
        raise ValueError("required must be a positive integer within the sample")
    if not isinstance(designs, Mapping):
        raise TypeError("expected a mapping of designs")
    names = _keys(designs)
    values = {}
    for name in names:
        data = designs[name]
        if not isinstance(data, Mapping) or _keys(data) != draws:
            raise ValueError(f"expected every declared draw for design {name!r}")
        costs = dict(data)
        if any(v is not None and (type(v) is not int or v < 0) for v in costs.values()):
            raise ValueError("use nonnegative integer thresholds or None")
        values[name] = costs
    blocked: dict[str, list[str]] = {}
    for key in draws:
        failures = [n for n in names if values[n][key] is None]
        if failures:
            blocked[key] = failures
    return draws, keep, values, blocked


def common_threshold(
    designs: Mapping[str, Mapping[str, int | None]],
    *,
    expected_draws: Iterable[str],
    required: int,
    retain: Iterable[str] = (),
) -> dict[str, Any]:
    """Return the least integer covering the required count and retained draws.

    Each design maps every draw key to the first acceptable nonnegative
    integer (for example a price in cents), or None if no value suffices.
    Acceptance must persist for every larger value. Use separate calls for
    independent groups. A joint draw must pass for every supplied design.
    """
    draws, keep, values, blocked = _prepare(designs, expected_draws, required, retain)
    names = sorted(values)
    joint: dict[str, int | None] = {}
    for key in draws:
        if key in blocked:
            joint[key] = None
        else:
            joint[key] = max(v for n in names if (v := values[n][key]) is not None)
    shared = _select(joint, required, keep)
    return {
        "format": "teax-common-threshold/v1",
        "inputs": digest_of([values, draws, required, keep]),
        "draws": len(draws),
        "required": required,
        "retained": keep,
        "separate": {n: _select(values[n], required, keep) for n in names},
        "joint": shared,
        "blocked": blocked,
        "limiting": {
            k: [n for n in names if values[n][k] == shared["threshold"]]
            for k in shared["boundary"]
        },
    }


def price_pairs(
    left: Mapping[str, int | None],
    right: Mapping[str, int | None],
    *,
    expected_draws: Iterable[str],
    required: int,
    retain: Iterable[str] = (),
) -> dict[str, Any]:
    """List every minimal pair of integer prices covering the same draws.

    A draw counts when both offers reach their own threshold on that draw.
    None prevents joint coverage at any price. Each pair covers at least
    required draws, including all retained draws. Neither price can fall
    by one unit with the other fixed. Return the actual count including ties.
    """
    draws, keep, values, blocked = _prepare(
        {"left": left, "right": right}, expected_draws, required, retain
    )
    pairs: list[dict[str, int]] = []
    result = {
        "format": "teax-price-pairs/v1",
        "inputs": digest_of([values, draws, required, keep]),
        "draws": len(draws),
        "required": required,
        "retained": keep,
        "eligible": len(draws) - len(blocked),
        "blocked": blocked,
        "pairs": pairs,
    }
    if len(draws) - len(blocked) < required or any(k in blocked for k in keep):
        return result

    # Every feasible pair already dominates the two retained minima.
    # Raising lower requirements to these floors preserves all feasible counts.
    low_a, low_b = (
        max((values[name][k] or 0 for k in keep), default=0)
        for name in ("left", "right")
    )
    points = []
    for k in draws:
        a, b = values["left"][k], values["right"][k]
        if a is not None and b is not None:
            points.append((max(a, low_a), max(b, low_b)))
    points.sort()

    # Among all draws affordable on the left, maintain the k smallest
    # right prices. A tie can extend past the heap's k entries.
    heap: list[int] = []
    seen: Counter[int] = Counter()
    kept: Counter[int] = Counter()
    for a, group in itertools.groupby(points, key=lambda p: p[0]):
        for _, b in group:
            seen[b] += 1
            kept[b] += 1
            heapq.heappush(heap, -b)
            if len(heap) > required:
                kept[-heapq.heappop(heap)] -= 1
        if len(heap) < required:
            continue
        price = -heap[0]
        if not pairs or price < pairs[-1]["right"]:
            pairs.append(
                {
                    "left": a,
                    "right": price,
                    "covered": required + seen[price] - kept[price],
                }
            )
    return result
