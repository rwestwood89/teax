"""Exact limits from a fixed finite set of equally weighted inputs."""

from itertools import combinations_with_replacement, permutations, product

import pytest

from simkit.study.assignment import assignment_bounds, threshold_bounds


def count(usable, assignment):
    assert sorted(assignment) == list(range(len(usable)))
    return sum(slot < n for slot, n in zip(assignment, usable, strict=True))


def test_all_small_thresholds():
    for n in range(1, 6):
        for rank in combinations_with_replacement(range(n + 1), n):
            scores = [count(rank, p) for p in permutations(range(n))]
            result = threshold_bounds(rank)
            assert (result.low.count, result.high.count) == (min(scores), max(scores))
            for extreme in (result.low, result.high):
                assert count(rank, extreme.indices) == extreme.count


def test_ties_unknown_and_order():
    for limits in product([None, 1, 3, 5], repeat=4):
        values = (3, 1, 4, 3)

        def score(p, limits=limits, values=values):
            assert sorted(p) == list(range(len(limits)))
            return sum(
                x is not None and values[j] <= x for j, x in zip(p, limits, strict=True)
            )

        totals = list(map(score, permutations(range(4))))
        result = assignment_bounds(limits, values)
        assert result.low.count == min(totals) == score(result.low.indices)
        assert result.high.count == max(totals) == score(result.high.indices)
        assert result == assignment_bounds(limits, values)


def test_exact_integer_boundary():
    a = 2**54
    bounds = assignment_bounds([a, a], [a + 1, a])
    assert bounds.low.count == bounds.high.count == 1


def test_negatives_and_float_boundary():
    result = assignment_bounds([-3.5, 0.0, 1], [-3.5, 1, 0])
    assert result.low.count == 1 and result.high.count == 3


def test_large_reversed_inputs():
    n = 20000
    result = assignment_bounds(range(n), range(n - 1, -1, -1))
    assert result.low.count == 1 and result.high.count == n
    assert result.high.indices == tuple(range(n - 1, -1, -1))


@pytest.mark.parametrize(
    "values", [[], [True], [None], [-1], [1.0], [2], ["1"], [0, 1, 4]]
)
def test_bad_thresholds(values):
    with pytest.raises(ValueError):
        threshold_bounds(values)


@pytest.mark.parametrize(
    "limits,values",
    [
        ([], []),
        ([1], []),
        ([0], [None]),
        ([float("nan")], [0]),
        ([0], [float("inf")]),
        ([True], [0]),
        ([0], [False]),
        (["1"], [1]),
        ([0], ["0"]),
    ],
)
def test_bad_inputs(limits, values):
    with pytest.raises(ValueError):
        assignment_bounds(limits, values)
