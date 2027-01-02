"""Known dispatch, ordering, continuity and costs at a shared meter."""

import json
import math
from pathlib import Path

import pytest
from simkit.core.series import Clock, Series, StepError

from battery_tea.modules.ac_storage import ACStorageFleet, ACStorageOffer


@pytest.fixture
def pair():
    values = json.loads(
        (Path(__file__).parents[1] / "fixtures/storage_hour.json").read_text()
    )
    del values["opening_mwh"], values["net_mw"]
    values.update(
        capital_available=1,
        fixed_om_available=1,
        cost_basis_year=2025,
        capital_usd_kwh=12.5,
        fixed_om_usd_kw_year=1.5,
        taper_below=0,
    )
    return {
        "a": ACStorageOffer(**values),
        "b": ACStorageOffer(**(values | {"ac_round_trip": 1, "output_mw": 8})),
    }


def site(pair, charge=("a", "b"), discharge=("a", "b")):
    return ACStorageFleet(pair, charge_order=charge, discharge_order=discharge)


def hours(net, first=0):
    return Series(Clock("meter", 3600, first), net)


@pytest.mark.parametrize(
    "charge, discharge, end, deficit",
    [
        (("a", "b"), ("a", "b"), (2, 0), 1),
        (("a", "b"), ("b", "a"), (2, 0), 1),
        (("b", "a"), ("a", "b"), (0, 2), 0),
        (("b", "a"), ("b", "a"), (2, 0), 0),
    ],
)
def test_charge_and_discharge_independent(pair, charge, discharge, end, deficit):
    x = site(pair, charge, discharge).dispatch(hours([12, -9]), {"a": 0, "b": 0})
    assert tuple(x.traces[f"closing_mwh__{k}"].values[-1] for k in ("a", "b")) == end
    assert x.totals["deficit_mwh"] == deficit
    assert x.totals["conversion_loss_mwh"] == (2 if charge[0] == "a" else 1)
    assert x.totals["surplus_mwh"] == 0


def test_residual_must_not_net(pair):
    x = site(pair).dispatch(hours([20, -16]), {"a": 0, "b": 0})
    assert x.traces["residual_mwh"].values == (4, -4)
    assert x.totals["surplus_mwh"] == x.totals["deficit_mwh"] == 4
    assert x.totals["charge_mwh"] == 16 and x.totals["discharge_mwh"] == 12
    assert x.totals["conversion_loss_mwh"] == 2
    assert x.totals["charge_mwh__b"] == 8
    assert x.next_state.values == {"opening_mwh__a": 2, "opening_mwh__b": 0}


def test_no_purchase():
    base = ACStorageFleet({}, charge_order=(), discharge_order=())
    x = base.dispatch(hours([10, 0, -12]), {})
    assert x.traces["residual_mwh"].values == (10, 0, -12)
    assert x.totals["deficit_mwh"] == 12
    assert base.quote(2025) == {"capital": 0, "annual": 0}
    with pytest.raises(ValueError):
        base.quote(False)


def test_matches_two_one_block_runs_with_idle_losses(pair):
    pair["b"] = ACStorageOffer(
        **(pair["b"].model_dump() | {"daily_retention": 0.96, "taper_below": 0.75})
    )
    net = hours([30, 1, 0, -1, -20, 2, 6, 18, 10, -30, -15] * 19)
    initial = {"a": 13, "b": 11}
    full = site(pair).dispatch(net, initial)
    signal = net
    for k, asset in pair.items():
        step = asset.dispatch(signal, initial[k])
        signal = step.traces["residual_mwh"]
        for field, values in step.traces.items():
            if field != "residual_mwh":
                assert full.traces[f"{field}__{k}"] == values
    assert full.traces["residual_mwh"] == signal
    assert full.totals["idle_loss_mwh"] > 0
    t = full.totals
    assert math.fsum(initial.values()) + math.fsum(net.values) == pytest.approx(
        math.fsum(full.next_state.values.values())
        + t["surplus_mwh"]
        - t["deficit_mwh"]
        + t["idle_loss_mwh"]
        + t["conversion_loss_mwh"]
    )


def test_restart_identifies_controller_and_plant(pair):
    initial = {"a": 12, "b": 4}
    x = site(pair)
    a = x.dispatch(hours([7, -4]), initial)
    net = hours([-6, 8, 0], 2)
    b = x.dispatch(net, a.next_state)
    all_hours = x.dispatch(hours([7, -4, -6, 8, 0]), initial)
    assert b.next_state == all_hours.next_state
    for k, v in all_hours.traces.items():
        assert a.traces[k].values + b.traces[k].values == v.values
    # Dictionary insertion order and finance charges do not alter dispatch.
    changed = pair["b"].model_copy(update={"capital_usd_kwh": 5})
    assert site({"b": changed, "a": pair["a"]}).dispatch(net, a.next_state) == b
    for fleet in (
        site(pair, charge=("b", "a")),
        site(pair, discharge=("b", "a")),
        site(pair | {"b": changed.model_copy(update={"output_mw": 2})}),
    ):
        with pytest.raises(ValueError, match="continuation"):
            fleet.dispatch(net, a.next_state)
    with pytest.raises(ValueError, match="continuation"):
        x.dispatch(net, b.next_state)


@pytest.mark.parametrize(
    "order", [("a", "c"), ("a", "a"), ("a",), ("b", "a", "c"), "ab", {"a", "b"}]
)
def test_order_is_a_permutation(pair, order):
    for key in ("charge", "discharge"):
        with pytest.raises((TypeError, ValueError)):
            site(pair, **{key: order})


def test_checks_first_hour(pair):
    x = site(pair)
    for state in ({"a": 1}, {"a": 0, "b": 0, "c": 0}, {"a": True, "b": 0}):
        with pytest.raises(ValueError):
            x.dispatch(hours([0]), state)
    with pytest.raises(StepError, match="interval 13"):
        x.dispatch(hours([0], 13), {"a": 10, "b": 21})
    with pytest.raises(ValueError):
        x.dispatch(Series(Clock("meter", 900), [1]), {"a": 1, "b": 1})


def test_quotes(pair):
    a = site(pair)
    assert a.quote(2025) == {"capital": 500000, "annual": 18000}
    with pytest.raises(ValueError, match="year"):
        a.quote(2026)
    pair["a"] = pair["a"].model_copy(
        update={"capital_available": 0, "capital_usd_kwh": 0}
    )
    assert site(pair).quote(2025) == {"capital": None, "annual": 18000}
    pair["b"] = pair["b"].model_copy(
        update={"fixed_om_available": 0, "fixed_om_usd_kw_year": 0}
    )
    assert site(pair).quote(2025) == {"capital": None, "annual": None}
    assert a.quote(2025) == {"capital": 500000, "annual": 18000}


def test_offer_snapshot(pair):
    x = site(pair)
    pair["a"] = pair["a"].model_copy(update={"input_mw": 1})
    pair["b"] = pair["b"].model_copy(update={"output_mwh": -5})
    assert x.dispatch(hours([16]), {"a": 0, "b": 0}).totals["charge_mwh"] == 16
    with pytest.raises(ValueError):
        site(pair)
