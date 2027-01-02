"""Meter conventions and transfer of deliverable energy across hours."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from simkit.core.pipeline import execute_pipeline
from simkit.core.series import Clock, Series, StepError

from battery_tea import create_battery_registry
from battery_tea.modules.ac_storage import ACStorageModule, ACStorageOffer
from battery_tea.modules.ac_storage.module import StorageInputs

FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def hour():
    return json.loads((FIXTURES / "storage_hour.json").read_text())


@pytest.fixture
def terms(hour):
    return {k: v for k, v in hour.items() if k not in ("net_mw", "opening_mwh")} | {
        "capital_available": 1,
        "fixed_om_available": 1,
        "cost_basis_year": 2025,
        "capital_usd_kwh": 12.5,
        "fixed_om_usd_kw_year": 1.5,
    }


def test_pipeline(tmp_path):
    result = execute_pipeline(
        spec_path=FIXTURES / "pipeline_configs" / "storage_hour.yaml",
        output_dir=tmp_path,
        registry=create_battery_registry(),
        custom_schema_types=[StorageInputs],
    )
    folder = Path(result.manifest.base_output_dir) / result.manifest.run_directory
    wanted = {
        "charge": 4,
        "discharge": 0,
        "closing": 20,
        "residual": 1,
        "idle": 0,
        "conversion": 1,
    }
    assert {x.channel for x in result.manifest.artifacts} == set(wanted)
    for key, value in wanted.items():
        assert json.loads((folder / f"{key}.json").read_text()) == value


def test_price_bases(terms):
    asset = ACStorageOffer(**terms)
    assert asset.quote(2025) == {"capital": 250000, "annual": 6000}
    with pytest.raises(ValueError, match="year"):
        asset.quote(2026)
    terms.update(capital_usd_kwh=0, capital_available=0, fixed_om_usd_kw_year=0)
    assert ACStorageOffer(**terms).quote(2025) == {"capital": None, "annual": 0}
    terms.update(capital_available=1, fixed_om_available=0)
    assert ACStorageOffer(**terms).quote(2025) == {"capital": 0, "annual": None}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("input_mw", False),
        ("output_mw", float("inf")),
        ("output_mwh", 0),
        ("ac_round_trip", 0),
        ("ac_round_trip", 1.001),
        ("daily_retention", -0.1),
        ("daily_retention", 1.01),
        ("taper_below", 1.01),
        ("taper_below", float("nan")),
        ("fixed_om_usd_kw_year", -1),
        ("capital_usd_kwh", "5"),
        ("capital_available", 0),
        ("capital_available", True),
        ("fixed_om_available", 0),
        ("fixed_om_available", 2),
        ("cost_basis_year", 2025.25),
        ("cost_basis_year", False),
        ("extra", 0),
    ],
)
def test_bad_terms(terms, key, value):
    with pytest.raises(ValidationError):
        ACStorageOffer(**(terms | {key: value}))


def test_inventory_and_balance(terms):
    terms["daily_retention"] = 0.99**24
    excess = [-20, 0, 30, 20, 20, 20, -50, -5]
    a = ACStorageOffer(**terms)
    result = a.dispatch(Series(Clock("hourly", 3600), excess), 5)
    prior = 5
    for i, net in enumerate(excess):
        row = {k: v.values[i] for k, v in result.traces.items()}
        charge = row["charge_mwh"]
        discharge = row["discharge_mwh"]
        assert 0 <= charge <= 8 and 0 <= discharge <= 4 and not charge * discharge
        assert row["idle_loss_mwh"] == pytest.approx(prior * 0.01)
        assert row["conversion_loss_mwh"] == pytest.approx(charge * 0.25)
        assert row["residual_mwh"] + charge - discharge == pytest.approx(net)
        assert row["closing_mwh"] == pytest.approx(
            prior * 0.99 + charge * 0.75 - discharge
        )
        prior = row["closing_mwh"]
        assert 0 <= prior <= 20
    assert result.traces["discharge_mwh"].values[0] == pytest.approx(4 * 4.95 / 10)
    assert max(result.traces["charge_mwh"].values) == 8
    assert max(result.traces["discharge_mwh"].values) == 4
    assert result.next_state.values["opening_mwh"] == prior
    t = result.totals
    assert 5 + sum(excess) == pytest.approx(
        prior + t["idle_loss_mwh"] + t["conversion_loss_mwh"] + t["residual_mwh"]
    )


def test_full_day_and_empty_store(terms):
    asset = ACStorageOffer(**(terms | {"daily_retention": 0.95, "taper_below": 0}))
    a = asset.dispatch(Series(Clock("day", 3600), [0] * 24), 20)
    assert a.next_state.values["opening_mwh"] == pytest.approx(19)
    assert a.totals["idle_loss_mwh"] == pytest.approx(1)
    b = asset.dispatch(Series(Clock("day", 3600), [-5, -1]), 0)
    assert b.totals["discharge_mwh"] == 0
    assert b.totals["residual_mwh"] == -6


def test_continuation(terms):
    asset = ACStorageOffer(**terms)
    first = asset.dispatch(Series(Clock("week", 3600), [3, -1]), 4)
    next_inputs = Series(Clock("week", 3600, 2), [2, -3])
    later = asset.dispatch(next_inputs, first.next_state)
    whole = asset.dispatch(Series(Clock("week", 3600), [3, -1, 2, -3]), 4)
    assert later.next_state == whole.next_state
    assert all(
        first.traces[k].values + later.traces[k].values == v.values
        for k, v in whole.traces.items()
    )
    changed = ACStorageOffer(**(terms | {"ac_round_trip": 0.8}))
    with pytest.raises(ValueError, match="continuation"):
        changed.dispatch(next_inputs, first.next_state)
    with pytest.raises(ValueError, match="continuation"):
        asset.dispatch(next_inputs, later.next_state)
    with pytest.raises(ValueError, match="clocks"):
        asset.dispatch(Series(Clock("week", 1800), [4]), 1)
    with pytest.raises(StepError, match="interval 2"):
        asset.dispatch(next_inputs, 21)


@pytest.mark.parametrize(
    "fields",
    [
        {"opening_mwh": 20.1},
        {"net_mw": float("nan")},
        {"input_mw": 0},
        {"opening_mwh": -1},
    ],
)
def test_direct_validation(hour, fields):
    with pytest.raises(ValidationError):
        ACStorageModule().run(**(hour | fields))
