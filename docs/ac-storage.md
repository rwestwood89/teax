# Dispatch a storage offer at one AC connection

Use `ACStorage` to answer how much surplus electricity a block can absorb this hour, or how much of a deficit it can cover. The caller supplies the net power at the connection. Supply a positive value in MW for surplus generation and a negative value for a deficit. Each step lasts one hour. The [module](../packages/battery-tea-demo/battery_tea/modules/ac_storage/module.py) lives in the battery example package. It uses the [fixed-step runner](fixed-step.md) in teax-simkit.

## Start a run and continue it

The following numbers are illustrative. A store with 17 MWh available has room for another 3 MWh. With 75% round-trip efficiency it absorbs 4 of the 5 MWh offered, loses 1 MWh in conversion and leaves 1 MWh for other uses. Next hour the store supplies 4 of the 7 MWh requested. Another source must cover 3 MWh.

```python
from battery_tea.modules.ac_storage import ACStorageOffer
from simkit.core.series import Clock, Series

offer = ACStorageOffer(
    input_mw=8, output_mw=4, output_mwh=20,
    ac_round_trip=0.75, daily_retention=1.0, taper_below=0.5,
    cost_basis_year=2025, capital_available=1, fixed_om_available=0,
    capital_usd_kwh=12.5, fixed_om_usd_kw_year=0,
)
a = offer.dispatch(Series(Clock("site", 3600), [5]), initial=17)
b = offer.dispatch(Series(Clock("site", 3600, first=1), [-7]), a.next_state)
assert a.traces["residual_mwh"].values == (1,)
assert b.traces["residual_mwh"].values == (-3,)
assert b.next_state.values["opening_mwh"] == 16
assert offer.quote(2025) == {"capital": 250000, "annual": None}
```

The opening and closing inventories count energy deliverable at the meter. Each hour applies the 24th root of daily retention to the opening inventory. Charging takes the entire active conversion loss, so discharging one MWh removes one deliverable MWh. The controller caps input by the surplus, charging power and available space. It caps discharge by the deficit, remaining energy and discharge power. Below the chosen fraction of full inventory, discharge power falls in proportion to retained energy. A zero fraction disables this reduction.

A continuation requires the next interval on the same axis, identical physical ratings and the same controller version. Pass an explicit opening energy when starting a different plant. To run a second store behind the first, give it the first store's residual series and its own opening inventory. The numerical value in MWh equals average MW only for a one-hour interval. The order gives priority to the first store.

Each result retains the closing inventory trace. It also retains traces and totals for charge, discharge, idle loss, conversion loss and signed residual. Sum deficits and surpluses separately when measuring unmet load and curtailment. They can cancel in the signed total. The example does not schedule generators, reserve power, age equipment or control the terminal inventory.

## Run one step in a pipeline

From packages/battery-tea-demo, run the [pipeline](../packages/battery-tea-demo/battery_tea/tests/fixtures/pipeline_configs/storage_hour.yaml) on its [example inputs](../packages/battery-tea-demo/battery_tea/tests/fixtures/storage_hour.json). The six exit files give the same answer as the first step above.

```python
from tempfile import TemporaryDirectory
from pathlib import Path
from battery_tea import create_battery_registry
from battery_tea.modules.ac_storage.module import StorageInputs
from simkit.core.pipeline import execute_pipeline

with TemporaryDirectory() as folder:
    run = execute_pipeline(
        spec_path=Path("battery_tea/tests/fixtures/pipeline_configs/storage_hour.yaml"),
        output_dir=Path(folder),
        registry=create_battery_registry(),
        custom_schema_types=[StorageInputs],
    )
    root = Path(run.manifest.base_output_dir) / run.manifest.run_directory
    assert float((root / "closing.json").read_text()) == 20
```

## Compare costs

Use the capital rate in USD per deliverable kWh and annual maintenance rate in USD per kW of discharge power. Each availability flag is integer 0 or 1. An unavailable price takes a zero placeholder and returns `None`. An enabled zero returns a known zero. Convert all amounts to the intended dollar year before comparing offers. The quote rejects a different year.

The separate SimplePerformanceSim example starts half way through its allowed state range and splits efficiency between charge and discharge. Its prices and net load choose the direction of operation. Use the AC module when an external controller supplies the imbalance and the energy rating is already measured as deliverable energy.

## Give stores different charging and discharge priorities

`ACStorageFleet` takes the same offers as the single-store example. Name each block separately, including copies of the same design. Specify both orders from first to last. The example below uses two illustrative blocks. The more efficient one charges first. The other one discharges first.

```python
from battery_tea.modules.ac_storage import ACStorageFleet, ACStorageOffer
from simkit.core.series import Clock, Series

common = dict(
    input_mw=8, output_mwh=20, daily_retention=1, taper_below=0,
    cost_basis_year=2025, capital_available=1, fixed_om_available=0,
    capital_usd_kwh=12.5, fixed_om_usd_kw_year=0,
)
plant = ACStorageFleet(
    {
        "a": ACStorageOffer(**common, output_mw=4, ac_round_trip=0.75),
        "b": ACStorageOffer(**common, output_mw=8, ac_round_trip=1),
    },
    charge_order=("b", "a"),
    discharge_order=("a", "b"),
)
start = plant.dispatch(Series(Clock("site", 3600), [12, -9]), {"a": 0, "b": 0})
assert start.traces["closing_mwh__a"].values == (3, 0)
assert start.traces["closing_mwh__b"].values == (8, 2)
assert start.totals["conversion_loss_mwh"] == 1
next_hour = plant.dispatch(Series(Clock("site", 3600, first=2), [-7]), start.next_state)
assert next_hour.totals["deficit_mwh"] == 5
assert plant.quote(2025) == {"capital": 500000, "annual": None}
```

In hour one, block b takes 8 MWh and block a takes 4 MWh. The conversion loss leaves 11 MWh available. In hour two, block a supplies its 3 MWh and block b supplies 6 MWh. The remaining 2 MWh in b cover only part of hour three.

Use ASCII identifiers as names. Both orders must contain each name exactly once. The order of the offer mapping is immaterial. Each store sees what remains after higher-priority stores act. Idle losses apply to every store each hour. The simulation uses fixed priority without looking ahead. Supply an empty mapping and two empty orders for the same meter without storage.

Read `surplus_mwh` for energy left after charging, and `deficit_mwh` for what another source must supply. They are positive magnitudes, summed separately. The signed `residual_mwh` trace retains direction. Charge, discharge, conversion loss and idle loss are available for the whole fleet and for each named store. Append `__` and its name to select that store. Closing energy is per store. Each call reports totals only over its own hours.

Passing `next_state` checks the clock, plant ratings, names, controller and both priority orders. To test a new order from the same starting point, start a new run with explicit opening energy by name. Changing a price alone preserves the physical continuation. Each cost category requires a price for every installed block and all offers must use the requested dollar year.
