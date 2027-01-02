"""Thresholds use the same named draws, including blocked draws and all ties."""

import itertools
import json

import pytest

from simkit.study.thresholds import common_threshold

A = {"clear": 10, "storm": 20, "cold": 30}
B = {"cold": 10, "storm": 20, "clear": 30}


def run(values, count=2, retain=()):
    return common_threshold(values, expected_draws=A, required=count, retain=retain)


def test_separate_thresholds_miss_common_draws():
    out = run({"a": A, "b": B})
    assert out["separate"]["a"]["threshold"] == out["separate"]["b"]["threshold"] == 20
    assert out["joint"] == {
        "threshold": 30,
        "eligible": 3,
        "below": ["storm"],
        "boundary": ["clear", "cold"],
        "covered": ["clear", "cold", "storm"],
    }
    assert out["limiting"] == {"clear": ["b"], "cold": ["a"]}
    assert json.loads(json.dumps(out)) == out


def test_retain_a_cohort_even_when_another_is_cheaper():
    baseline = run({"a": A})["joint"]["covered"]
    result = run({"b": B}, retain=baseline)
    assert result["joint"]["threshold"] == 30
    assert result["joint"]["below"] == ["cold", "storm"]
    assert result["retained"] == ["clear", "storm"]


def test_unreachable_retained_draw():
    result = run({"b": dict(B, clear=None)}, retain=["clear"])
    assert result["joint"] == {
        "threshold": None,
        "eligible": 2,
        "below": [],
        "boundary": [],
        "covered": [],
    }
    assert result["blocked"] == {"clear": ["b"]}
    assert result["limiting"] == {}


def test_every_design_needs_the_same_draw():
    out = run({"a": dict(A, cold=None), "b": dict(B, clear=None)})
    assert all(s["threshold"] == 20 for s in out["separate"].values())
    assert out["blocked"] == {"clear": ["b"], "cold": ["a"]}
    assert out["joint"]["threshold"] is None and out["joint"]["eligible"] == 1


def test_ties_multiple_designs_precise_integers():
    big = 2**57 + 1
    costs = {"storm": 0, "cold": big, "clear": big - 1}
    out = run({"a": costs, "b": dict(costs, clear=big), "c": costs})
    assert out["joint"]["threshold"] == big
    assert out["limiting"] == {"cold": ["a", "b", "c"], "clear": ["b"]}
    assert out["separate"]["c"]["threshold"] == big - 1
    assert run({"a": costs}, 1)["joint"]["threshold"] == 0


def test_reordering_and_generators():
    out = common_threshold(
        {"b": dict(reversed(B.items())), "a": A},
        expected_draws=iter(B),
        required=1,
        retain=iter(["cold", "clear"]),
    )
    assert run({"a": A, "b": B}, 1, ["clear", "cold"]) == out
    assert (
        run({"a": A, "b": dict(B, storm=19)}, 1, ["clear", "cold"])["inputs"]
        != out["inputs"]
    )


def test_small_grids_against_enumeration():
    for values in itertools.product([0, 1, 2, None], repeat=4):
        costs = {
            "a": dict(zip(("x", "y"), values[:2])),
            "b": dict(zip(("x", "y"), values[2:])),
        }
        for count, keep in itertools.product([1, 2], [[], ["x"], ["x", "y"]]):
            out = common_threshold(
                costs, expected_draws=["x", "y"], required=count, retain=keep
            )

            def passed(limit, costs=costs):
                return sorted(
                    d
                    for d in ("x", "y")
                    if all(q[d] is not None and q[d] <= limit for q in costs.values())
                )

            price = next(
                (
                    z
                    for z in range(3)
                    if len(passed(z)) >= count and set(keep) <= set(passed(z))
                ),
                None,
            )
            assert out["joint"]["threshold"] == price
            if price is not None:
                assert out["joint"]["covered"] == passed(price)
                assert out["joint"]["below"] == passed(price - 1)


@pytest.mark.parametrize("x", [True, 1.0, float("inf"), float("nan"), "3", -1, [], {}])
def test_bad_threshold(x):
    with pytest.raises(ValueError):
        run({"a": dict(A, cold=x)})


@pytest.mark.parametrize("count", [-1, 0, 4, True, 1.2, "1"])
def test_bad_count(count):
    with pytest.raises(ValueError):
        run({"a": A}, count)


@pytest.mark.parametrize(
    "values",
    [
        {},
        {" ": A},
        {1: A},
        {"a": {}},
        {"a": dict(A, extra=5)},
        {"a": None},
        {"a": {"clear": 0, "storm": 1}},
    ],
)
def test_bad_design(values):
    with pytest.raises(ValueError):
        run(values)


@pytest.mark.parametrize(
    "keep", [["storm", "storm"], ["missing"], [""], [None], "storm"]
)
def test_bad_retained(keep):
    with pytest.raises((TypeError, ValueError)):
        run({"a": A}, retain=keep)


@pytest.mark.parametrize("draws", ["a", [], ["a", "a"], [" "], [1]])
def test_bad_axis(draws):
    with pytest.raises((TypeError, ValueError)):
        common_threshold({"x": {"a": 1}}, expected_draws=draws, required=1)


def test_designs_need_names():
    with pytest.raises(TypeError):
        common_threshold([A, B], expected_draws=A, required=1)
