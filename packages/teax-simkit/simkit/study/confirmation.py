"""Simultaneous tests of whole-draw success rates for a fixed iid sample.

Declare the family before drawing the sample. A design may impose multiple
checks within a draw. Reduce them to a single pass per declared outcome.
Only different draws need to be independent.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction
from typing import Any

from .identity import digest_of


def _names(names: Iterable[str]) -> list[str]:
    if isinstance(names, (str, bytes)):
        raise TypeError("expected a collection of names")
    keys = list(names)
    if (
        not keys
        or any(not isinstance(k, str) or not k.strip() for k in keys)
        or len(keys) != len(set(keys))
    ):
        raise ValueError("expected unique nonblank names")
    return sorted(keys)


def _ratio(value: Sequence[int]) -> Fraction:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or any(type(v) is not int for v in value)
        or not 0 < value[0] < value[1]
    ):
        raise ValueError("expected a ratio strictly between zero and one")
    q = Fraction(*value)
    if not 0 < float(q) < 1:
        raise ValueError("ratio too close to an endpoint")
    return q


def _pair(value: Fraction) -> list[int]:
    return [value.numerator, value.denominator]


def plan(
    *,
    draws: Iterable[str],
    targets: Mapping[str, Sequence[int]],
    risk: Sequence[int] = (1, 20),
) -> dict[str, Any]:
    """Return a JSON plan. risk bounds the probability of any missed interval.

    Targets and family risk are numerator/denominator pairs. Save the plan
    and its identifier before observing any outcomes.
    """
    if not isinstance(targets, Mapping):
        raise TypeError("targets must map checks to rates")
    names = _names(targets)
    alpha = _ratio(risk)
    if not float(alpha / (2 * len(names))) > 0:
        raise ValueError("tail probability too small")
    data = {
        "format": "teax-confirmation-plan/v1",
        "draws": _names(draws),
        "risk": _pair(alpha),
        "targets": {k: _pair(_ratio(targets[k])) for k in names},
    }
    return data | {"id": digest_of(data)}


def _exact_tail(n: int, count: int, p: Fraction) -> Fraction:
    """Probability of at most count successes. Used only near a decision tie."""
    if count == n:
        return Fraction(1)
    if count > n // 2:
        return 1 - _exact_tail(n, n - count - 1, 1 - p)
    a, b = p.numerator, p.denominator - p.numerator
    weight = b**n
    total = weight
    for j in range(count):
        weight = weight * (n - j) * a // ((j + 1) * b)
        total += weight
    return Fraction(total, p.denominator**n)


def _interval(n: int, count: int, target: Fraction, tail: Fraction) -> dict[str, Any]:
    try:
        from scipy.special import betainccinv, betaincinv
    except ImportError as error:
        raise ImportError(
            "install teax-simkit[confirmation] for binomial intervals"
        ) from error
    level = float(tail)
    lower = float(betaincinv(count, n - count + 1, level)) if count else 0.0
    upper = float(betainccinv(count + 1, n - count, level)) if count < n else 1.0
    if not (0 <= lower <= upper <= 1):
        raise ArithmeticError("invalid binomial endpoints")
    goal = float(target)
    # A rounded endpoint can appear to equal a rational target. Resolve
    # ties on the exact binomial tails. Equality supports the lower test,
    # and leaves the upper test unresolved.
    support = lower >= goal
    below = upper < goal
    if abs(lower - goal) <= 1e-13:
        support = _exact_tail(n, n - count, 1 - target) <= tail
    if abs(upper - goal) <= 1e-13:
        below = _exact_tail(n, count, target) < tail
    if support and below:
        raise ArithmeticError("inconsistent binomial decisions")
    return {
        "count": count,
        "low": lower,
        "high": upper,
        "decision": "supports" if support else "below" if below else "unresolved",
    }


def _checked(spec: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, Mapping) or set(spec) != {
        "format",
        "draws",
        "targets",
        "risk",
        "id",
    }:
        raise ValueError("expected a complete confirmation plan")
    expected = plan(draws=spec["draws"], targets=spec["targets"], risk=spec["risk"])
    if expected != dict(spec):
        raise ValueError("changed confirmation plan")
    return expected


def boundaries(spec: Mapping[str, Any]) -> dict[str, dict[str, int | None]]:
    """Find the first supporting and last failing counts before collecting data.

    A missing boundary means no count can give that decision for this plan.
    """
    checked = _checked(spec)
    n = len(checked["draws"])
    targets = checked["targets"]
    tail = _ratio(checked["risk"]) / (2 * len(targets))
    counts = range(n + 1)
    ranks = {"below": 0, "unresolved": 1, "supports": 2}

    def limits(target: Fraction) -> dict[str, int | None]:
        def rank(count: int) -> int:
            return ranks[_interval(n, count, target, tail)["decision"]]

        first = bisect_left(counts, 2, key=rank)
        last = bisect_left(counts, 1, key=rank) - 1
        return {
            "first_support": first if first <= n else None,
            "last_below": last if last >= 0 else None,
        }

    rates = {k: _ratio(v) for k, v in targets.items()}
    found = {t: limits(t) for t in set(rates.values())}
    return {k: found[v].copy() for k, v in rates.items()}


def confirm(
    spec: Mapping[str, Any], outcomes: Mapping[str, Mapping[str, bool]]
) -> dict[str, Any]:
    """Check a complete fixed family using two-sided Clopper-Pearson intervals.

    The union bound holds for checks sharing the same draws. The caller
    supplies independent, identically distributed draws and must not tune
    the checks or stop early on the basis of their outcomes.
    """
    expected = _checked(spec)
    keys = expected["draws"]
    tests = expected["targets"]
    if not isinstance(outcomes, Mapping) or _names(outcomes) != list(tests):
        raise ValueError("expected every declared check")
    prepared = {}
    for name in tests:
        records = outcomes[name]
        if not isinstance(records, Mapping) or _names(records) != keys:
            raise ValueError("different draw keys")
        decisions = [records[key] for key in keys]
        if any(type(x) is not bool for x in decisions):
            raise ValueError("expected a boolean outcome for each draw")
        prepared[name] = decisions
    tail = _ratio(expected["risk"]) / (2 * len(tests))
    return {
        "format": "teax-confirmation/v1",
        "plan": expected["id"],
        "inputs": digest_of([expected["id"], prepared]),
        "draws": len(keys),
        "tail": _pair(tail),
        "results": {
            name: _interval(len(keys), sum(prepared[name]), _ratio(tests[name]), tail)
            for name in tests
        },
    }
