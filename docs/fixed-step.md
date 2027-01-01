# Run a scalar module over time

Use [run_steps](../packages/teax-simkit/simkit/core/series.py) when a module consumes one sample from each input stream and the next interval needs one or more results from the preceding interval. The module owns the equations. The runner checks the input names, interval alignment, output fields and feedback. It calls the module once per interval and reports the axis and interval of a failed call.

```python
from simkit.core.series import Clock, Series, StepPlan, run_steps

def balance(in_mwh, out_mwh, prior_mwh):
    change = in_mwh - out_mwh
    return {"change_mwh": change, "closing_mwh": prior_mwh + change}

plan = StepPlan(
    name="Balance",
    seconds=3600,
    samples=("in_mwh", "out_mwh"),
    fixed=(),
    previous=(("prior_mwh", "closing_mwh"),),
    trace=("closing_mwh",),
    total=("change_mwh",),
)
clock = Clock("experiment", 3600)
first = run_steps(
    plan, balance,
    {"in_mwh": Series(clock, [3, 0]), "out_mwh": Series(clock, [1, 5])},
    {}, {"prior_mwh": 10},
)
assert first.traces["closing_mwh"].values == (12, 7)
assert first.totals["change_mwh"] == -3
next_clock = Clock("experiment", 3600, first=2)
second = run_steps(
    plan, balance,
    {"in_mwh": Series(next_clock, [7]), "out_mwh": Series(next_clock, [0])},
    {}, first.next_state,
)
assert second.next_state.values["prior_mwh"] == 14
```

The callable accepts named real values and returns a mapping or a TEAx ModuleResult whose data model dumps to that mapping. Pass the bound run method of a generated scalar module after verifying the package and checking the role mapping against the generated fields. Each fixed field gets one scalar per call. All feedback inputs update together from the designated traces after a successful step. Every total also has a trace. Totals sum step values over this call with math.fsum. Integrate rates into quantities in the module before summing.

Use an explicit state mapping to initialize a run. To continue a run pass the preceding next_state, which requires the same plan, axis and duration and the exact next index. It does not certify that the callable, source data or fixed settings stayed the same. Save their identities separately for replay. A clock names an elapsed-time axis and uses integer seconds. Its first index is zero-based. The caller checks raw timestamps, converts units and chooses a calendar before constructing the series. Use separate axes for different calendars. The runner cannot see missing dates inside an already packed array.

The Python API operates independently of the pipeline executor. It adds no package fields, new model snapshot versions or automatic series entry types in YAML. A model with several coupled calculations can expose one step callable. This implementation has no implicit iteration within a step. Keep one trace per output in memory, or use a bounded block size and pass state forward. Long studies may need a compiled equivalent with independent numerical checks.
