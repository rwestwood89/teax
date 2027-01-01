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

## Continue a run after a process stops

For a long, deterministic calculation, supply a dedicated SQLite file and the **entire** original set of samples every time. This example uses the ledger, plan and clock above. The caller assigns a new implementation identity whenever the callable or its dependencies change.

```python
from pathlib import Path
from simkit.core.series_record import run_recorded_steps

samples = {
    "in_mwh": Series(clock, [3, 0, 7]),
    "out_mwh": Series(clock, [1, 5, 0]),
}
result = run_recorded_steps(
    Path("ledger.sqlite"), plan, balance, samples, {}, {"prior_mwh": 10},
    implementation="balance-example-v1", block_size=2,
)
assert result.next_state.values["prior_mwh"] == 14
assert result.totals["change_mwh"] == 4
```

Repeat the same call to resume. A completed call returns the saved traces without stepping again. You can change the block size. Each complete block commits the float64 output columns, offset, count, checksum and new completed length together. A crash during interval 7 of a ten-interval block repeats those seven intervals. Use a pure calculation because work in an unfinished block can run again. Two writers cannot save the same block.

Before continuing, the runner checks the plan, clock, samples including future values, fixed inputs, opening state and implementation identity. It checks the stored blocks for gaps and damage, then reconstructs the next opening state from the last feedback outputs. It sums the original values in order across the entire series, including recovered blocks. Both the inputs and the returned traces must fit in memory.

Use a trusted local directory and a regular file. Keep separate files for different input sets. The checks detect accidental changes. A caller who reuses the same implementation name for changed code can get old results. For a generated package, verify its seal and use a digest of the package manifest, role map, solver code and dependencies. Keep those artifacts alongside the study.
