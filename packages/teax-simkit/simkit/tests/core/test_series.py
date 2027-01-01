import math

import numpy as np
import pytest
from pydantic import BaseModel

from simkit.core.base import ModuleResult
from simkit.core.series import Clock, Series, StepError, StepPlan, run_steps


@pytest.fixture
def plan():
    return StepPlan(
        "Ledger",
        3600,
        ("inflow", "outflow"),
        ("gain",),
        (("prior", "balance"),),
        ("balance",),
        ("change",),
    )


def ledger(inflow, outflow, gain, prior):
    change = gain * (inflow - outflow)
    return {"change": change, "balance": prior + change}


def trial(plan, step=ledger, clock=None, start=None):
    clock = clock or Clock("normal", 3600)
    return run_steps(
        plan,
        step,
        {"inflow": Series(clock, [2, 1]), "outflow": Series(clock, [1, 3])},
        {"gain": 2},
        {"prior": 5} if start is None else start,
    )


def test_two_stream_feedback_and_resume(plan):
    a = trial(plan)
    b = trial(plan, start=a.next_state, clock=Clock("normal", 3600, 2))
    assert a.traces["balance"].values == (7, 3)
    assert b.traces["balance"].values == (5, 1)
    assert b.totals == {"change": -2}
    assert b.next_state.clock.first == 4
    assert b.next_state.values == {"prior": 1}
    assert a.next_state.values == {"prior": 3}
    with pytest.raises(TypeError):
        a.next_state.values["prior"] = 42


def test_module_result(plan):
    class Output(BaseModel):
        balance: float
        change: float

    def module(**kwargs):
        return ModuleResult(Output(**ledger(**kwargs)))

    assert trial(plan, module) == trial(plan)


@pytest.mark.parametrize(
    "clock",
    [
        Clock("normal", 3600, 1),
        Clock("normal", 3600, 3),
        Clock("other", 3600, 2),
        Clock("normal", 1800, 2),
    ],
)
def test_resume_rejects_gap_overlap_or_wrong_grid(plan, clock):
    with pytest.raises(ValueError):
        trial(plan, start=trial(plan).next_state, clock=clock)


@pytest.mark.parametrize(
    "other",
    [
        Series(Clock("other", 3600), [1, 2]),
        Series(Clock("a", 3600, 1), [1, 2]),
        Series(Clock("a", 3600), [1]),
        Series(Clock("a", 1800), [1, 2]),
    ],
)
def test_alignment_before_step(plan, other):
    with pytest.raises(ValueError):
        run_steps(
            plan,
            lambda **kw: pytest.fail("ran"),
            {"inflow": Series(Clock("a", 3600), [2, 3]), "outflow": other},
            {"gain": 1},
            {"prior": 0},
        )


@pytest.mark.parametrize(
    "values",
    [
        [],
        [1, False],
        [1, math.inf],
        [math.nan],
        ["1"],
        [[1]],
        np.array([1 + 2j]),
        [2**53 + 1],
    ],
)
def test_invalid_samples(values):
    with pytest.raises(ValueError):
        Series(Clock("a", 3600), values)


def test_input_copy():
    raw = np.array([1, 2])
    series = Series(Clock("x", 1), raw)
    raw[0] = 42
    assert series.values == (1.0, 2.0)


@pytest.mark.parametrize(
    "args", [("", 3600), ("x", False), ("x", 0), ("x", -1), ("x", 1, -1), ("x", 1, 0.1)]
)
def test_invalid_clock(args):
    with pytest.raises(ValueError):
        Clock(*args)


@pytest.mark.parametrize(
    "outputs",
    [
        {},
        {"change": 1, "balance": 2, "lost": 3},
        {"balance": 1, "change": math.inf},
        {"balance": True, "change": 0},
        [1, 2],
    ],
)
def test_bad_result_is_located(plan, outputs):
    with pytest.raises(StepError, match="Ledger.*17"):
        trial(plan, lambda **kw: outputs, Clock("normal", 3600, 17))


def test_failure_is_located_and_chained(plan):
    def broken(**kwargs):
        if kwargs["inflow"] == 1:
            raise ArithmeticError("invalid physical inputs")
        return ledger(**kwargs)

    with pytest.raises(StepError, match="Ledger.*20") as exc:
        trial(plan, broken, Clock("normal", 3600, 19))
    assert isinstance(exc.value.__cause__, ArithmeticError)


def test_sums_and_no_feedback():
    plan = StepPlan("Sum", 1, ("a",), (), (), (), ("v",))
    result = run_steps(
        plan,
        lambda a: {"v": a},
        {"a": Series(Clock("seconds", 1), [1e16, 1, -1e16])},
        {},
        {},
    )
    assert result.totals == {"v": 1}
    assert result.next_state.values == {}


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", ""),
        ("seconds", 0),
        ("samples", ()),
        ("samples", ("inflow", "prior")),
        ("fixed", ("inflow",)),
        ("previous", (("prior", "change"),)),
        ("previous", (("x", "balance"), ("y", "balance"))),
        ("previous", (("prior",),)),
        ("trace", ("class",)),
        ("total", ["change"]),
    ],
)
def test_invalid_plan(plan, field, value):
    from dataclasses import replace

    with pytest.raises(ValueError):
        replace(plan, **{field: value})


def test_wrong_plan_and_argument_names(plan):
    from dataclasses import replace

    a = trial(plan)
    with pytest.raises(ValueError):
        trial(
            replace(plan, name="Other"),
            start=a.next_state,
            clock=Clock("normal", 3600, 2),
        )
    for initial in ({"x": 2}, {"prior": 1, "y": 2}, {"prior": False}):
        with pytest.raises(ValueError):
            trial(plan, start=initial)
    with pytest.raises(ValueError):
        trial(plan, clock=Clock("normal", 1))
    with pytest.raises(ValueError):
        run_steps(plan, ledger, {}, {"gain": 2}, {"prior": 1})
    with pytest.raises(ValueError):
        run_steps(
            plan,
            ledger,
            {
                "inflow": Series(Clock("a", 3600), [1]),
                "outflow": Series(Clock("a", 3600), [2]),
            },
            {},
            {"prior": 1},
        )


def test_two_states_swap_simultaneously():
    plan = StepPlan(
        "Swap", 60, ("x",), (), (("a", "left"), ("b", "right")), ("left", "right"), ()
    )
    result = run_steps(
        plan,
        lambda x, a, b: {"left": b + x, "right": a - x},
        {"x": Series(Clock("a", 60), [1, 2])},
        {},
        {"a": 2, "b": 3},
    )
    assert result.traces["left"].values == (4, 3)
    assert result.traces["right"].values == (1, 2)
