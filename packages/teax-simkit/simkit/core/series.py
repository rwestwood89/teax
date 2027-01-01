"""Run a named scalar calculation on synchronized, fixed-duration samples."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from keyword import iskeyword
from types import MappingProxyType

import numpy as np

from .base import ModuleResult


def _number(value: object) -> float:
    if type(value) is float and math.isfinite(value):
        return value
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(
        value, bool
    ):
        try:
            converted = float(value)
        except OverflowError as error:
            raise ValueError("outside scalar range") from error
        if math.isfinite(converted):
            if isinstance(value, (int, np.integer)):
                if int(converted) == int(value):
                    return converted
            elif converted == value:
                return converted
    raise ValueError("expected a finite real sample representable as float")


@dataclass(frozen=True)
class Clock:
    """The first interval of a series on a caller-named, zero-based simulation axis."""

    axis: str
    seconds: int
    first: int = 0

    def __post_init__(self) -> None:
        if (
            not isinstance(self.axis, str)
            or not self.axis.strip()
            or type(self.seconds) is not int
            or self.seconds <= 0
            or type(self.first) is not int
            or self.first < 0
        ):
            raise ValueError("invalid series axis, interval seconds or first index")


@dataclass(frozen=True, init=False)
class Series:
    """Owned finite values, one per consecutive interval from clock.first."""

    clock: Clock
    values: tuple[float, ...]

    def __init__(self, clock: Clock, values: Sequence[float] | np.ndarray):
        if (
            not isinstance(clock, Clock)
            or isinstance(values, (str, bytes))
            or not isinstance(values, (Sequence, np.ndarray))
        ):
            raise TypeError("expected a clock and ordered numeric samples")
        if isinstance(values, np.ndarray) and (
            values.ndim != 1
            or values.dtype.kind not in "iuf"
            or np.ma.isMaskedArray(values)
        ):
            raise ValueError("expected a one-dimensional numeric array without masks")
        data = tuple(_number(v) for v in values)
        if not data:
            raise ValueError("empty time series")
        object.__setattr__(self, "clock", clock)
        object.__setattr__(self, "values", data)


@dataclass(frozen=True)
class StepPlan:
    """Names of step arguments and results. Feedback pairs map input to prior output."""

    name: str
    seconds: int
    samples: tuple[str, ...]
    fixed: tuple[str, ...]
    previous: tuple[tuple[str, str], ...]
    trace: tuple[str, ...]
    total: tuple[str, ...]

    def __post_init__(self) -> None:
        if (
            not isinstance(self.name, str)
            or not self.name.strip()
            or type(self.seconds) is not int
            or self.seconds <= 0
        ):
            raise ValueError(
                "expected a named calculation and positive duration in seconds"
            )
        if not all(
            isinstance(v, tuple)
            for v in (self.samples, self.fixed, self.previous, self.trace, self.total)
        ) or not all(isinstance(v, tuple) and len(v) == 2 for v in self.previous):
            raise ValueError(
                "role declarations must be tuples and feedback entries must be pairs"
            )
        fields = self.samples + self.fixed + self.state_names + self.trace + self.total
        if (
            not self.samples
            or not (self.trace or self.total)
            or not all(
                isinstance(f, str) and f.isidentifier() and not iskeyword(f)
                for f in fields
            )
            or len(set(fields)) != len(fields)
        ):
            raise ValueError("missing or ambiguous input or result fields")
        sources = [v for _, v in self.previous]
        if not all(isinstance(v, str) and v in self.trace for v in sources) or len(
            set(sources)
        ) != len(sources):
            raise ValueError("feedback must identify distinct traces")

    @property
    def state_names(self) -> tuple[str, ...]:
        return tuple(k for k, _ in self.previous)


def _fields(names: tuple[str, ...], raw: Mapping[str, float]) -> dict[str, float]:
    if not isinstance(raw, Mapping) or set(raw) != set(names):
        raise ValueError(f"expected exactly {names}")
    return {k: _number(raw[k]) for k in names}


@dataclass(frozen=True)
class StepState:
    """Scalar feedback at the opening of the next interval."""

    plan: StepPlan
    clock: Clock
    values: Mapping[str, float]

    def __post_init__(self) -> None:
        if (
            not isinstance(self.plan, StepPlan)
            or not isinstance(self.clock, Clock)
            or self.clock.seconds != self.plan.seconds
        ):
            raise ValueError("invalid state plan or interval")
        object.__setattr__(
            self,
            "values",
            MappingProxyType(_fields(self.plan.state_names, self.values)),
        )


@dataclass(frozen=True)
class StepResult:
    traces: Mapping[str, Series]
    totals: Mapping[str, float]
    next_state: StepState


class StepError(RuntimeError):
    """A scalar module or its output check failed at a named interval."""


def run_steps(
    plan: StepPlan,
    step: Callable[..., Mapping[str, float] | ModuleResult],
    samples: Mapping[str, Series],
    fixed: Mapping[str, float],
    initial: Mapping[str, float] | StepState,
) -> StepResult:
    """Run left to right, applying all feedback only after validating each result.

    Supply a mapping for an explicit start, or the prior result's next_state
    to require contiguous intervals. Totals cover just the current call.
    """
    if (
        not isinstance(samples, Mapping)
        or set(samples) != set(plan.samples)
        or not all(isinstance(v, Series) for v in samples.values())
    ):
        raise ValueError("sample fields differ from declaration")
    first = samples[plan.samples[0]]
    clock = first.clock
    size = len(first.values)
    if clock.seconds != plan.seconds or any(
        v.clock != clock or len(v.values) != size for v in samples.values()
    ):
        raise ValueError("time series clocks or lengths disagree")
    if isinstance(initial, StepState):
        if initial.plan != plan or initial.clock != clock:
            raise ValueError("continuation requires the same plan and next interval")
        initial = initial.values
    args = _fields(plan.fixed, fixed) | _fields(plan.state_names, initial)
    streams = {k: samples[k].values for k in plan.samples}
    traces = {k: [] for k in plan.trace + plan.total}
    outputs = set(traces)
    for i in range(size):
        for k, stream in streams.items():
            args[k] = stream[i]
        try:
            result = step(**args)
            if isinstance(result, ModuleResult):
                result = result.data.model_dump()
            if not isinstance(result, Mapping) or result.keys() != outputs:
                raise ValueError("result fields differ from declaration")
            for k, values in traces.items():
                values.append(_number(result[k]))
        except Exception as error:
            raise StepError(
                f"{plan.name} failed on {clock.axis} at interval {clock.first + i}"
            ) from error
        for k, source in plan.previous:
            args[k] = traces[source][-1]
    state = StepState(
        plan,
        Clock(clock.axis, clock.seconds, clock.first + size),
        {k: args[k] for k in plan.state_names},
    )
    return StepResult(
        MappingProxyType({k: Series(clock, v) for k, v in traces.items()}),
        MappingProxyType({k: math.fsum(traces[k]) for k in plan.total}),
        state,
    )
