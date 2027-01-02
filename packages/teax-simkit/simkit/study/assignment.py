"""Bounds on a pass count when one input can be reassigned among fixed draws."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Assignment:
    """Assign original input indices to draws in their original order."""

    count: int
    indices: tuple[int, ...]


@dataclass(frozen=True)
class AssignmentBounds:
    """Smallest and largest attainable counts, each with a realizing permutation."""

    low: Assignment
    high: Assignment


def threshold_bounds(acceptable: Sequence[int]) -> AssignmentBounds:
    """Match n ordered values to n draws, using each value exactly once.

    Draw i accepts the first acceptable[i] values, including an empty or
    complete prefix. The returned indices are zero-based ranks. For an
    unsorted input and inclusive numerical limits, use assignment_bounds.

    Uses O(n log n) time and O(n) space. Every draw has equal weight.
    """
    sizes = tuple(acceptable)
    n = len(sizes)
    if not n or any(type(k) is not int or not 0 <= k <= n for k in sizes):
        raise ValueError("expected n positive and n prefix sizes between 0 and n")
    order = sorted(range(n), key=sizes.__getitem__)
    # For the first i+1 draws at most k can pass. Among the last n-i
    # draws at most n-k can fail. Take the strongest bound from each side.
    failures = max(i + 1 - sizes[j] for i, j in enumerate(order))
    passes = max(sizes[j] - i for i, j in enumerate(order))

    def assign(offset: int, expected: int) -> Assignment:
        indices = [0] * n
        for i, j in enumerate(order):
            indices[j] = (i + offset) % n
        if sum(rank < k for rank, k in zip(indices, sizes, strict=True)) != expected:
            raise ArithmeticError("assignment did not attain the bound")
        return Assignment(expected, tuple(indices))

    # With +passes all unwrapped ranks are at least k and fail.
    # With -failures all unwrapped ranks are less than k and pass.
    return AssignmentBounds(assign(passes, passes), assign(-failures, n - failures))


def _number(x: object) -> bool:
    return type(x) is int or (type(x) is float and isfinite(x))


def assignment_bounds(
    limits: Sequence[int | float | None], values: Sequence[int | float]
) -> AssignmentBounds:
    """Pass draw i if its assigned value is at most limits[i]. None always fails.

    Each index in either returned assignment refers to the original values,
    including when two values are equal. No averaging or resampling occurs.
    Keep limits independent of the assignment. Marginal bounds for different
    decisions need not be attainable together.
    """
    cutoffs, inputs = tuple(limits), tuple(values)
    if not cutoffs or len(cutoffs) != len(inputs):
        raise ValueError("expected two nonempty sequences of the same length")
    if not all(_number(x) for x in inputs) or not all(
        x is None or _number(x) for x in cutoffs
    ):
        raise ValueError("expected finite numeric values and numeric or absent limits")
    order = sorted(range(len(inputs)), key=inputs.__getitem__)
    ordered = [inputs[j] for j in order]
    counts = [0 if x is None else bisect_right(ordered, x) for x in cutoffs]
    bounds = threshold_bounds(counts)

    def restore(result: Assignment) -> Assignment:
        return Assignment(result.count, tuple(order[k] for k in result.indices))

    return AssignmentBounds(restore(bounds.low), restore(bounds.high))
