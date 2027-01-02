"""Compare all distinct two-price tradeoffs with direct enumeration."""

import itertools
import json
import random

import pytest

from simkit.study.thresholds import common_threshold, price_pairs


def solve(points, n, keep=()):
    left, right = ({str(i): r[j] for i, r in enumerate(points)} for j in range(2))
    return price_pairs(left, right, expected_draws=left, required=n, retain=keep)


def brute(points, n, keep):
    levels = sorted({v for pair in points for v in pair if v is not None})
    pairs = []
    best = None
    for a, b in itertools.product(levels, repeat=2):
        if best is not None and b >= best:
            continue
        seen = {
            str(i)
            for i, (x, y) in enumerate(points)
            if x is not None and y is not None and x <= a and y <= b
        }
        if len(seen) >= n and set(keep) <= seen:
            pairs.append({"left": a, "right": b, "covered": len(seen)})
            best = b
    return pairs


def test_tied_and_retained():
    points = [(10, 30), (20, 20), (20, 20), (30, 10), (1, None)]
    result = solve(points, 3)
    assert result["pairs"] == [
        {"left": 20, "right": 30, "covered": 3},
        {"left": 30, "right": 20, "covered": 3},
    ]
    assert result["eligible"] == 4 and result["blocked"] == {"4": ["right"]}
    assert json.loads(json.dumps(result)) == result
    assert solve(points, 1, ["4"])["pairs"] == []
    assert solve(points, 5)["pairs"] == []
    assert solve(points, 1, ["0", "3"])["pairs"] == [
        {"left": 30, "right": 30, "covered": 4}
    ]


def test_beyond_float_precision_and_zero():
    n = 2**57
    points = [(0, n + 1), (0, n + 1), (n, n), (n + 1, 0)]
    assert solve(points, 1)["pairs"] == brute(points, 1, [])
    assert solve(points, 1)["pairs"][0]["covered"] == 2


def test_small_grid():
    for v in itertools.product([0, 1, 2, None], repeat=4):
        pts = [v[:2], v[2:]]
        for n, keep in itertools.product([1, 2], [[], ["1"], ["0", "1"]]):
            assert solve(pts, n, keep)["pairs"] == brute(pts, n, keep)


def test_many_draws():
    source = random.Random(809)
    for _ in range(100):
        levels = [None, *range(12)]
        pts = [(source.choice(levels), source.choice(levels)) for _ in range(30)]
        n = source.randint(1, 30)
        keep = source.sample([str(i) for i in range(30)], source.randint(0, 4))
        result = solve(pts, n, keep)
        assert result["pairs"] == brute(pts, n, keep)
        values = {
            k: {str(i): r[j] for i, r in enumerate(pts)}
            for j, k in enumerate(["A", "B"])
        }
        out = common_threshold(
            values, expected_draws=values["A"], required=n, retain=keep
        )
        assert (
            min((max(p["left"], p["right"]) for p in result["pairs"]), default=None)
            == out["joint"]["threshold"]
        )


def test_identity_and_order():
    left = {"a": 10, "b": 20}
    right = {"a": 12, "b": 3}

    def go(x, y, keep=()):
        return price_pairs(
            x, y, expected_draws=iter(["b", "a"]), required=1, retain=iter(keep)
        )

    result = go(left, right)
    assert go(dict(reversed(left.items())), right) == result
    assert go(right, left)["inputs"] != result["inputs"]
    assert go(left, right, ["a"])["inputs"] != result["inputs"]
    assert go(left, dict(right, b=4))["inputs"] != result["inputs"]


@pytest.mark.parametrize(
    "x,y,n,keep",
    [
        ({"d": True}, {"d": 1}, 1, []),
        ({"d": 0}, {"d": 2.5}, 1, []),
        ({"d": 1}, {}, 1, []),
        ({"d": 1}, {"d": 1}, True, []),
        ({"d": 1}, {"d": 1}, 1, ["missing"]),
        ({"d": 1}, {"d": 1}, 1, ["d", "d"]),
        ({"d": 1}, {"d": -1}, 1, []),
    ],
)
def test_invalid(x, y, n, keep):
    with pytest.raises(ValueError):
        price_pairs(x, y, expected_draws=["d"], required=n, retain=keep)
