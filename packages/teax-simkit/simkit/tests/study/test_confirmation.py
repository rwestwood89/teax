"""Small exact examples and large-sample independent checks for fixed trials."""

import json
import math

import pytest

from simkit.study.confirmation import boundaries, confirm, plan


def design(n=6):
    return plan(
        draws=(f"d{i}" for i in range(n)), targets={"cost": (1, 2), "load": (9, 10)}
    )


def decisions(n=6):
    return {
        "cost": {f"d{i}": i % 2 == 0 for i in range(n)},
        "load": {f"d{i}": True for i in range(n)},
    }


def test_exchange_format():
    spec = design()
    assert spec == json.loads(json.dumps(spec))
    assert spec == plan(
        draws=reversed(spec["draws"]), targets={"load": (9, 10), "cost": (1, 2)}
    )
    assert spec["risk"] == [1, 20]
    assert spec["targets"] == {"cost": [1, 2], "load": [9, 10]}
    assert spec["id"] != design(7)["id"]


@pytest.mark.parametrize("values", [[], ["", "b"], ["a", "a"], "abc", ["a", 0]])
def test_missing_names(values):
    with pytest.raises((TypeError, ValueError)):
        plan(draws=values, targets={"a": (1, 2)})


@pytest.mark.parametrize(
    "value",
    [
        (0, 2),
        (2, 2),
        (-1, 100),
        (3, 2),
        (True, 2),
        (0.5, 1),
        1,
        "1/2",
        (1,),
        (1, 10**500),
    ],
)
def test_ratios(value):
    with pytest.raises(ValueError):
        plan(draws=["d"], targets={"target": value})
    with pytest.raises(ValueError):
        plan(draws=["d"], targets={"target": (1, 2)}, risk=value)


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "other",
        "skip",
        "extra",
        "failure",
        "number",
        "null",
        "edited",
        "field",
    ],
)
def test_no_partial_analysis(change):
    p, rows = design(), decisions()
    if change == "missing":
        rows.pop("cost")
    if change == "other":
        rows["new"] = rows["load"]
    if change == "skip":
        rows["cost"].pop("d5")
    if change == "extra":
        rows["cost"]["d6"] = True
    if change == "failure":
        rows["cost"]["d1"] = "failed"
    if change == "number":
        rows["load"]["d1"] = 1
    if change == "null":
        rows["load"]["d1"] = None
    if change == "edited":
        p["targets"]["load"] = [1, 3]
    if change == "field":
        p["ignore"] = ["d1"]
    with pytest.raises(ValueError):
        confirm(p, rows)


def stats():
    return pytest.importorskip("scipy.stats")


def test_permutation_and_evidence():
    stats()
    p, rows = design(), decisions()
    result = confirm(p, rows)
    assert result == json.loads(json.dumps(result, allow_nan=False))
    assert result == confirm(
        p, {k: dict(reversed(d.items())) for k, d in reversed(rows.items())}
    )
    assert result["plan"] == p["id"]
    assert result["tail"] == [1, 80]
    assert result["results"]["cost"]["count"] == 3
    assert result["results"]["load"]["count"] == 6
    assert result["results"]["load"]["low"] == pytest.approx((1 / 80) ** (1 / 6))
    assert result["results"]["load"]["decision"] == "unresolved"
    rows["cost"]["d1"], rows["cost"]["d0"] = True, False
    new = confirm(p, rows)
    assert new["results"] == result["results"]
    assert new["inputs"] != result["inputs"]


def test_threshold_at_endpoint():
    stats()
    for passes, target, decision in [
        (True, (1, 40), "supports"),
        (False, (39, 40), "unresolved"),
    ]:
        p = plan(draws=["d"], targets={"x": target})
        value = confirm(p, {"x": {"d": passes}})["results"]["x"]
        assert value["decision"] == decision


@pytest.mark.parametrize("n", [1, 2, 5, 20, 101])
def test_every_count(n):
    stats()
    keys = [str(i) for i in range(n)]
    p = plan(draws=keys, targets={"price": (2, 5)}, risk=(1, 10))

    def pmf(k, x):
        return math.comb(n, k) * x**k * (1 - x) ** (n - k)

    for passed in range(n + 1):
        result = confirm(p, {"price": {k: int(k) < passed for k in keys}})["results"][
            "price"
        ]
        low, high = result["low"], result["high"]
        if passed:
            assert sum(pmf(k, low) for k in range(passed, n + 1)) == pytest.approx(
                0.05, abs=2e-12
            )
        else:
            assert low == 0
        if passed < n:
            assert sum(pmf(k, high) for k in range(passed + 1)) == pytest.approx(
                0.05, abs=2e-12
            )
        else:
            assert high == 1
        support = sum(pmf(k, 0.4) for k in range(passed, n + 1)) <= 0.05
        below = sum(pmf(k, 0.4) for k in range(passed + 1)) < 0.05
        assert result["decision"] == (
            "supports" if support else "below" if below else "unresolved"
        )


def test_rare_failures():
    binom = stats().binom
    n = 12288
    draws = [str(i) for i in range(n)]
    thresholds = {f"gate{j}": (999, 1000) for j in range(24)}
    spec = plan(draws=draws, targets=thresholds)
    report = confirm(
        spec, {k: {i: int(i) >= j for i in draws} for j, k in enumerate(thresholds)}
    )
    for j, key in enumerate(thresholds):
        result = report["results"][key]
        tail = 0.025 / 24
        expected = (
            "supports"
            if binom.sf(n - j - 1, n, 0.999) <= tail
            else "below"
            if binom.cdf(n - j, n, 0.999) < tail
            else "unresolved"
        )
        assert result["decision"] == expected
        assert result["count"] == n - j


@pytest.mark.parametrize("n", [1, 3, 10, 60])
def test_precommit_counts(n):
    stats()
    keys = list(map(str, range(n)))
    p = plan(draws=keys, targets={"x": (1, 2), "repeat": (1, 2), "z": (99, 100)})
    edges = boundaries(p)
    for i in range(n + 1):
        rows = dict.fromkeys(keys, False)
        rows.update(dict.fromkeys(keys[:i], True))
        actual = confirm(p, dict.fromkeys(edges, rows))["results"]
        for key, edge in edges.items():
            low, high = edge["last_below"], edge["first_support"]
            assert (low is not None and i <= low) == (
                actual[key]["decision"] == "below"
            )
            assert (high is not None and i >= high) == (
                actual[key]["decision"] == "supports"
            )
    assert edges["z"]["first_support"] is None
    edges["x"]["last_below"] = 999
    assert edges["repeat"]["last_below"] != 999
