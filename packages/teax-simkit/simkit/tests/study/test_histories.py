"""A draw, including all its required histories, is one observation."""

import json
import math
from itertools import product
from sys import float_info

import pytest

from simkit.study.histories import DrawPair, compare_histories
from simkit.study.paired import Outcome


def side(values, passes=(True, True)):
    return [
        Outcome(k, passed, v)
        for k, v, passed in zip(("a", "b"), values, passes, strict=True)
    ]


def pair(left=(1, 10), right=(8, 9)):
    return DrawPair("d", side(left), side(right))


def report(*rows):
    return compare_histories(rows, expected_draws=["d"], histories=["a", "b"])


def test_pair_before_taking_extremes():
    result = report(pair())
    item = result["records"][0]
    assert item["minimum"] == {"history": "b", "left": 10, "right": 9, "delta": -1}
    assert item["maximum"] == {"history": "a", "left": 1, "right": 8, "delta": 7}
    assert result["complete"]["direction"]["crosses_zero"] == 1


def test_each_draw_counts_once_even_if_a_failure_repeats():
    one = DrawPair("one", side([1, 2]), side([2, 3], [False, False]))
    two = DrawPair("two", side([1, 7], [False, True]), side([1, 3]))
    three = DrawPair("three", side([7, 5]), side([5, 3]))
    out = compare_histories(
        iter([two, one, three]),
        expected_draws=["one", "two", "three"],
        histories=["a", "b"],
    )
    assert out["passes"] == {"left_only": 1, "right_only": 1, "both": 1, "neither": 0}
    assert out["complete"]["minimum"]["p50"] == -2
    assert out["complete"]["maximum"]["p50"] == 0
    assert out["complete"]["direction"]["never_higher"] == 1
    assert out["complete_passing"]["maximum"]["count"] == 1
    assert out["records"][0]["right_failures"] == ["a", "b"]
    assert out["records"][1]["minimum"]["history"] == "a"
    assert out["records"][1]["maximum"]["history"] == "a"
    assert out["by_history"]["a"]["passes"] == out["passes"]
    assert out["by_history"]["b"]["passes"]["both"] == 2


@pytest.mark.parametrize(
    "values,category",
    [
        ((1, None), "missing"),
        ((2, math.inf), "nonfinite"),
        ((math.nan, 1), "nonfinite"),
        ((float_info.max, 1), "overflow"),
    ],
)
def test_incomplete_history_never_makes_an_extreme(values, category):
    out = report(pair([-float_info.max, 1], values))
    rec = out["records"][0]
    assert rec["minimum"] is rec["maximum"] is None
    assert category in rec["unavailable"].values()
    assert out["passes"]["both"] == out["incomplete"] == 1
    assert out["complete"]["minimum"]["count"] == 0
    assert out["complete_passing"]["maximum"]["mean"] is None
    json.dumps(out, allow_nan=False)


def test_direction_and_order():
    labels = ["lower", "never_higher", "crosses_zero", "equal", "never_lower", "higher"]
    for (lo, hi), label in zip(
        [(i, j) for i, j in product([-1, 0, 1], repeat=2) if i <= j],
        labels,
        strict=True,
    ):
        rec = pair((0, 0), (lo, hi))
        first = report(rec)
        assert first["complete"]["direction"][label] == 1
        assert first == compare_histories(
            [DrawPair("d", reversed(rec.left), iter(rec.right))],
            expected_draws=["d"],
            histories=["b", "a"],
        )


@pytest.mark.parametrize(
    "draws,histories",
    [
        ([], ["a", "b"]),
        (["d"], []),
        (["d", "d"], ["a", "b"]),
        (["d"], ["a", "a"]),
        (["x"], ["a", "b"]),
        (["d"], ["a"]),
        (["d"], ["a", "b", "c"]),
        (["d", "x"], ["a", "b"]),
        (["d"], "ab"),
        ("d", ["a", "b"]),
        ([True], ["a", "b"]),
        (["d"], ["", "b"]),
    ],
)
def test_exact_coverage(draws, histories):
    with pytest.raises((ValueError, TypeError)):
        compare_histories([pair()], expected_draws=draws, histories=histories)


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [pair(), pair()],
        [DrawPair("d", side([1, 2]), side([1, 2])[:1])],
        [DrawPair("d", side([1, 2]), [Outcome("a", True, 1)] * 2)],
        [pair(right=(True, 3))],
        [DrawPair("d", side([1, 2], [1, True]), side([1, 2]))],
    ],
)
def test_reject_damaged_inputs(rows):
    with pytest.raises(ValueError):
        report(*rows)
