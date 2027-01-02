"""Same draws, different designs. Keep failure and availability independent."""

import json
import math
import sys
from dataclasses import replace

import pytest

from simkit.study.identity import mint_candidate_id
from simkit.study.paired import Outcome, compare, compare_cases
from simkit.study.policy import DispositionPolicy
from simkit.study.query import StudyQuery
from simkit.study.sampling import SamplingStrategy

from .conftest import (
    COST_CH,
    FIXTURE_DIR,
    GRID_VAR,
    STUDY_ID,
    NamedFaultEvaluator,
    run_study,
)


def test_entry_changes_the_median_despite_lower_matched_prices():
    left = [Outcome("a", True, 9), Outcome("b", True, 13), Outcome("c", False, None)]
    right = [Outcome("c", False, 50), Outcome("b", True, 12), Outcome("a", False, 8)]
    report = compare(iter(left), iter(right))
    assert compare(left[::-1], right[::-1]) == report
    assert report["passes"] == {
        "both": 1,
        "left_only": 1,
        "right_only": 0,
        "neither": 1,
    }
    assert report["finite"] == {
        "both": 2,
        "left_only": 0,
        "right_only": 1,
        "neither": 0,
    }
    assert report["right"]["p50"] == 12 > report["left"]["p50"] == 11
    assert report["matched"]["right"]["p50"] == 10
    assert report["matched"]["lower"] == 2
    assert report["matched"]["right_minus_left"]["p50"] == -1
    assert report["matched_passing"]["left"]["mean"] == 13
    assert compare(right, left)["matched"]["higher"] == 2


@pytest.mark.parametrize("method", ["latin", "random"])
def test_independent_study_ids_and_input_order(method):
    s = SamplingStrategy([("x", 0, 5)], samples=61, seed=712, method=method)

    def run(name, shift):
        return [
            Outcome(json.dumps(inputs), True, inputs["x"] + shift)
            for _, inputs in s.propose(name)
        ]

    result = compare(run("baseline", 0), reversed(run("variant", 5)))
    assert result["matched"]["higher"] == result["passes"]["both"] == 61
    assert result["matched_passing"]["right_minus_left"]["p10"] == pytest.approx(5)


def test_missing_and_nonfinite_price_do_not_decide_service():
    a = [Outcome("1", True, None), Outcome("2", False, math.nan)]
    b = [Outcome("2", True, math.inf), Outcome("1", True, 0)]
    result = compare(a, b)
    assert result["left"]["missing"] == result["left"]["nonfinite"] == 1
    assert result["right"]["count"] == result["passes"]["right_only"] == 1
    assert result["passes"]["both"] == 1 and result["finite"]["both"] == 0
    assert result["matched_passing"]["right_minus_left"]["mean"] is None
    json.dumps(result, allow_nan=False)


def test_overflowing_delta_has_direction_but_no_finite_median():
    limit = sys.float_info.max
    report = compare([Outcome("1", True, -limit)], [Outcome("1", True, limit)])
    assert report["matched"]["higher"] == 1
    assert report["matched"]["right_minus_left"]["nonfinite"] == 1
    assert report["matched"]["right_minus_left"]["p50"] is None
    json.dumps(report, allow_nan=False)


good = Outcome("x", True, 1)


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [good, good],
        [Outcome("", True, 1)],
        [Outcome(1, True, 1)],
        [Outcome("y", True, 1)],
        [Outcome("x", 1, 1)],
        [Outcome("x", True, False)],
        [Outcome("x", True, "7")],
    ],
)
def test_refuse_ambiguous_pairs(rows):
    with pytest.raises(ValueError):
        compare([good], rows)


@pytest.fixture
def views(tmp_path, prepared):
    policy = DispositionPolicy(
        reject_candidate_ids=frozenset({mint_candidate_id(STUDY_ID, 5)})
    )
    store = run_study(tmp_path, prepared, NamedFaultEvaluator(prepared), policy)
    try:
        return StudyQuery(store, FIXTURE_DIR).cases()
    finally:
        store.close()


def test_real_store_failure_handling_and_unordered_pairs(views):
    rows = [
        x
        for x in views
        if x.state != "completed" or x.headline in ("violated", "not_assessed")
    ]
    assert len(rows) == 4
    result = compare_cases(rows, reversed(rows), output=COST_CH)
    assert result["executable_fingerprint"] == rows[0].executable_fingerprint
    assert result["passes"]["neither"] == 4
    assert result["matched"]["equal"] == result["left"]["missing"] == 2
    assert result["matched_passing"]["left"]["count"] == 0


def test_exclude_only_fixed_design_inputs(views):
    a, b = views[:2]
    report = compare_cases([a], [b], output=COST_CH, design_inputs=[GRID_VAR])
    assert report["left_design"] == {GRID_VAR: 6000}
    assert report["right_design"] == {GRID_VAR: 1000}
    assert report["passes"]["left_only"] == report["matched"]["equal"] == 1
    unconstrained = replace(b, headline=None, disposition="unconstrained")
    assert (
        compare_cases([a], [unconstrained], output=COST_CH, design_inputs=[GRID_VAR])[
            "passes"
        ]["both"]
        == 1
    )


def test_incompatible_studies_and_invalid_columns(views):
    a, b = views[:2]
    for others, names, reason in (
        ([replace(a, executable_fingerprint="different")], [], "fingerprint"),
        ([b], [], "draw keys"),
        ([a, a], [], "unique"),
        ([a, b], [GRID_VAR], "fixed"),
        ([a], ["unknown"], "missing"),
        ([a], [GRID_VAR, GRID_VAR], "distinct"),
        ([a], GRID_VAR, "distinct"),
        ([views[2]], [], "JSON"),
    ):
        with pytest.raises(ValueError, match=reason):
            compare_cases([a], others, output=COST_CH, design_inputs=names)
    with pytest.raises(ValueError, match="no case"):
        compare_cases([a], [a], output="typo")
