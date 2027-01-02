"""Operate named storage blocks behind a single AC connection."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from math import fsum

from simkit.core.series import Series, StepPlan, StepResult, StepState, run_steps

from .module import ACStorageModule, ACStorageOffer, Ratings

FLOWS = ("charge_mwh", "discharge_mwh", "idle_loss_mwh", "conversion_loss_mwh")


def _priority(order: Sequence[str], names: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(order, Sequence) or isinstance(order, (str, bytes)):
        raise TypeError("pass an ordered sequence of storage names")
    keys = tuple(order)
    if not all(isinstance(k, str) for k in keys) or tuple(sorted(keys)) != names:
        raise ValueError("list each storage name exactly once")
    return keys


class ACStorageFleet:
    """A snapshot of the offers and both priority orders. Empty means no storage."""

    def __init__(
        self,
        offers: Mapping[str, ACStorageOffer],
        *,
        charge_order: Sequence[str],
        discharge_order: Sequence[str],
    ) -> None:
        if not isinstance(offers, Mapping) or not all(
            isinstance(k, str)
            and k.isascii()
            and k.isidentifier()
            and isinstance(v, ACStorageOffer)
            for k, v in offers.items()
        ):
            raise ValueError("use ASCII identifiers and ACStorageOffer values")
        names = tuple(sorted(offers))
        self._charge = _priority(charge_order, names)
        self._discharge = _priority(discharge_order, names)
        self._offers = {k: ACStorageOffer(**offers[k].model_dump()) for k in names}
        self._ratings = {
            k: v.model_dump(include=set(Ratings.model_fields))
            for k, v in self._offers.items()
        }
        self._module = ACStorageModule()
        # The fixed inputs live in the controller. Include them and both orders
        # in its identity so the step runner can reject stale continuation states.
        identity = json.dumps(
            [
                self._module.name,
                self._module.version,
                self._ratings,
                self._charge,
                self._discharge,
            ],
            sort_keys=True,
            allow_nan=False,
            separators=(",", ":"),
        )
        self._plan = StepPlan(
            name="ac_fleet.v1" + identity,
            seconds=3600,
            samples=("net_mw",),
            fixed=(),
            previous=tuple((f"opening_mwh__{k}", f"closing_mwh__{k}") for k in names),
            trace=("residual_mwh",) + tuple(f"closing_mwh__{k}" for k in names),
            total=("surplus_mwh", "deficit_mwh")
            + FLOWS
            + tuple(f"{field}__{k}" for k in names for field in FLOWS),
        )

    def quote(self, year: int) -> dict[str, float | None]:
        """Combine each cost independently, retaining unknown amounts."""
        if type(year) is not int or year <= 0:
            raise ValueError("expected a positive dollar year")
        quotes = [offer.quote(year) for offer in self._offers.values()]
        result: dict[str, float | None] = {}
        for key in ("capital", "annual"):
            amounts = [q[key] for q in quotes]
            result[key] = (
                None if None in amounts else fsum(x for x in amounts if x is not None)
            )
        return result

    def _step(self, net_mw: float, **state: float) -> dict[str, float]:
        remaining = net_mw
        row: dict[str, float] = {}
        order = self._charge if net_mw >= 0 else self._discharge
        # Visit idle units too. Losses still apply once the residual reaches zero.
        for k in order:
            block = self._module.run(
                **self._ratings[k],
                opening_mwh=state[f"opening_mwh__{k}"],
                net_mw=remaining,
            ).data
            remaining = block.residual_mwh
            row[f"closing_mwh__{k}"] = block.closing_mwh
            for field in FLOWS:
                row[f"{field}__{k}"] = getattr(block, field)
        for field in FLOWS:
            row[field] = fsum(row[f"{field}__{k}"] for k in order)
        row["residual_mwh"] = remaining
        row["surplus_mwh"] = max(0.0, remaining)
        row["deficit_mwh"] = max(0.0, -remaining)
        return row

    def dispatch(
        self, net_mw: Series, initial: Mapping[str, float] | StepState
    ) -> StepResult:
        """Start with explicit MWh by block or continue with the previous next_state."""
        if isinstance(initial, StepState):
            state = initial
        else:
            if (
                not isinstance(initial, Mapping)
                or initial.keys() != self._offers.keys()
            ):
                raise ValueError("provide opening energy for each storage name")
            state = {f"opening_mwh__{k}": v for k, v in initial.items()}
        return run_steps(self._plan, self._step, {"net_mw": net_mw}, {}, state)
