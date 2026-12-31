import math

import pytest

from simkit.study.sampling import SamplingStrategy, summarize


@pytest.mark.parametrize("method", ["random", "latin"])
def test_replay_and_common_random_numbers(method):
    def make(seed, variables):
        return SamplingStrategy(variables, samples=32, seed=seed, method=method)

    axes = [("price", 1, 3), ("efficiency", 0, 1)]
    strategy = make(101, axes)
    first = list(strategy.propose("design_a"))
    assert first == list(strategy.propose("design_a"))
    second = list(make(101, axes).propose("design_b"))
    assert first[0][0] == "design_a:p0000"
    assert first[-1][0] == "design_a:p0031"
    assert [r for _, r in first] == [r for _, r in second]
    assert first != list(make(102, axes).propose("design_a"))
    assert strategy.config_fingerprint() != make(101, axes[::-1]).config_fingerprint()
    assert strategy.config_fingerprint() != make(102, axes).config_fingerprint()
    assert all(1 <= r["price"] < 3 and 0 <= r["efficiency"] < 1 for _, r in first)
    if method == "latin":
        for name, low, high in axes:
            assert {int((r[name] - low) * 32 / (high - low)) for _, r in first} == set(
                range(32)
            )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"variables": []},
        {"variables": [("x", 0, 1), ("x", 0, 2)]},
        {"variables": [("x", 2, 2)]},
        {"variables": [("x", 0, math.inf)]},
        {"variables": [("x", -1e308, 1e308)]},
        {"samples": 0},
        {"samples": True},
        {"seed": -1},
        {"method": "other"},
    ],
)
def test_invalid_config(kwargs):
    with pytest.raises(ValueError):
        SamplingStrategy(
            **({"variables": [("x", 0, 1)], "samples": 1, "seed": 0} | kwargs)
        )


def test_summary():
    result = summarize([0, 10, 20], [True, False, True])
    assert result == dict(count=3, mean=10, p10=2, p50=10, p90=18, failure_share=1 / 3)
    for values, flags in [([], []), ([1], []), ([math.nan], [False]), ([1], ["false"])]:
        with pytest.raises(ValueError):
            summarize(values, flags)
