"""One-hour dispatch at a common AC meter, with explicit deliverable inventory."""

from __future__ import annotations

from math import isfinite

from pydantic import ConfigDict, Field, model_validator
from simkit.config.schema import MultiOutput, StrictBaseModel
from simkit.core.base import ModuleBase, ModuleResult
from simkit.core.series import Series, StepPlan, StepResult, StepState, run_steps


class Ratings(StrictBaseModel):
    """Power is measured at the connection in both directions."""

    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    input_mw: float = Field(gt=0)
    output_mw: float = Field(gt=0)
    output_mwh: float = Field(gt=0)
    ac_round_trip: float = Field(gt=0, le=1)
    daily_retention: float = Field(gt=0, le=1)
    taper_below: float = Field(ge=0, le=1)


class ACStorageOffer(Ratings):
    """One block. Disabled cost fields require a zero placeholder."""

    cost_basis_year: int = Field(gt=0)
    capital_available: int = Field(ge=0, le=1)
    fixed_om_available: int = Field(ge=0, le=1)
    capital_usd_kwh: float = Field(ge=0)
    fixed_om_usd_kw_year: float = Field(ge=0)

    @model_validator(mode="after")
    def check_prices(self) -> ACStorageOffer:
        if (not self.capital_available and self.capital_usd_kwh) or (
            not self.fixed_om_available and self.fixed_om_usd_kw_year
        ):
            raise ValueError("an unavailable price requires a zero placeholder")
        return self

    def quote(self, year: int) -> dict[str, float | None]:
        """USD per block and USD per block-year, with no implicit currency conversion."""
        if type(year) is not int or year != self.cost_basis_year:
            raise ValueError("convert the offer to the requested dollar year first")
        costs = {
            "capital": 1000 * self.output_mwh * self.capital_usd_kwh
            if self.capital_available
            else None,
            "annual": 1000 * self.output_mw * self.fixed_om_usd_kw_year
            if self.fixed_om_available
            else None,
        }
        if any(x is not None and not isfinite(x) for x in costs.values()):
            raise ValueError("cost outside numeric range")
        return costs

    def dispatch(self, net_mw: Series, initial: float | StepState) -> StepResult:
        """Start with deliverable MWh or continue this physical plant on the next hour."""
        fixed = self.model_dump(include=set(Ratings.model_fields))
        step = ACStorageModule()
        # State continuation also checks the step plan. Bind it to the exact physical
        # inputs, so changing a rating requires an explicit opening inventory.
        identity = ",".join(float(fixed[k]).hex() for k in Ratings.model_fields)
        plan = StepPlan(
            name=f"{step.name}.{step.version}({identity})",
            seconds=3600,
            samples=("net_mw",),
            fixed=tuple(Ratings.model_fields),
            previous=(("opening_mwh", "closing_mwh"),),
            trace=("closing_mwh",),
            total=(
                "charge_mwh",
                "discharge_mwh",
                "idle_loss_mwh",
                "conversion_loss_mwh",
                "residual_mwh",
            ),
        )
        return run_steps(
            plan,
            step.run,
            {"net_mw": net_mw},
            fixed,
            initial if isinstance(initial, StepState) else {"opening_mwh": initial},
        )


class StorageInputs(Ratings):
    opening_mwh: float = Field(ge=0)
    net_mw: float

    @model_validator(mode="after")
    def check_opening(self) -> StorageInputs:
        if self.opening_mwh > self.output_mwh:
            raise ValueError("opening inventory exceeds deliverable capacity")
        return self


class StorageOutputs(MultiOutput):
    model_config = ConfigDict(allow_inf_nan=False)
    closing_mwh: float = Field(ge=0)
    charge_mwh: float = Field(ge=0)
    discharge_mwh: float = Field(ge=0)
    idle_loss_mwh: float = Field(ge=0)
    conversion_loss_mwh: float = Field(ge=0)
    residual_mwh: float


class ACStorageModule(ModuleBase[StorageInputs, StorageOutputs]):
    """Consume surplus AC power or meet a deficit for one hour, applying idle loss first."""

    name = "ac_storage"
    version = "v1"

    def validate_and_fill_default(self, **values: float) -> StorageInputs:
        return StorageInputs.model_validate(values)

    def run(self, **values: float) -> ModuleResult[StorageOutputs]:
        x = self.validate_and_fill_default(**values)
        kept = x.opening_mwh * x.daily_retention ** (1 / 24)
        knee = x.taper_below * x.output_mwh
        available = x.output_mw * (kept / knee) if kept < knee else x.output_mw
        charge = min(
            max(0.0, x.net_mw), x.input_mw, (x.output_mwh - kept) / x.ac_round_trip
        )
        discharge = min(max(0.0, -x.net_mw), available, kept)
        closing = min(x.output_mwh, kept + charge * x.ac_round_trip - discharge)
        return ModuleResult(
            StorageOutputs(
                charge_mwh=charge,
                discharge_mwh=discharge,
                closing_mwh=closing,
                idle_loss_mwh=x.opening_mwh - kept,
                conversion_loss_mwh=charge * (1 - x.ac_round_trip),
                residual_mwh=x.net_mw - charge + discharge,
            )
        )
