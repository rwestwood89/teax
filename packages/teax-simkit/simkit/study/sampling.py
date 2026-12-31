"""Seeded, paired uniform draws for the Python study API."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .identity import digest_of, mint_proposal_id


@dataclass(frozen=True)
class SamplingStrategy:
    """One stream per ordered axis. Repeat the config across designs to pair draws."""

    variables: Sequence[tuple[str, float, float]]
    samples: int
    seed: int
    method: str = "random"

    identity = "uniform-sampling/v1"

    def __post_init__(self) -> None:
        if type(self.samples) is not int or self.samples < 1:
            raise ValueError("samples must be a positive integer")
        if type(self.seed) is not int or self.seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        if self.method not in ("random", "latin"):
            raise ValueError("method must be random or latin")
        axes = []
        names = set()
        for name, low, high in self.variables:
            if not isinstance(name, str) or not name or name in names:
                raise ValueError("expected distinct nonempty variable names")
            if not all(type(x) in (int, float) for x in (low, high)):
                raise ValueError(f"expected numeric bounds for {name}")
            low, high = float(low), float(high)
            if not low < high or not math.isfinite(high - low):
                raise ValueError(f"invalid sampling interval for {name}")
            names.add(name)
            axes.append((name, low, high))
        if not axes:
            raise ValueError("at least one variable is required")
        object.__setattr__(self, "variables", tuple(axes))

    def config_fingerprint(self) -> str:
        # Replaying a study across a NumPy upgrade must start a new lineage.
        return digest_of(
            [np.__version__, self.variables, self.samples, self.seed, self.method]
        )

    def propose(self, study_id: str) -> Iterable[tuple[str, dict[str, float]]]:
        streams = np.random.SeedSequence(self.seed).spawn(len(self.variables))
        columns = {}
        for (name, low, high), stream in zip(self.variables, streams):
            rng = np.random.Generator(np.random.PCG64(stream))
            unit = rng.random(self.samples)
            if self.method == "latin":
                unit = (rng.permutation(self.samples) + unit) / self.samples
            # Roundoff must not move a proposal outside the half-open domain.
            columns[name] = np.minimum(
                low + (high - low) * unit, math.nextafter(high, low)
            )
        for index in range(self.samples):
            yield (
                mint_proposal_id(study_id, index),
                {key: float(values[index]) for key, values in columns.items()},
            )

    def observe(self, feedback: Any) -> None:
        pass


def summarize(
    values: Sequence[float], passed: Sequence[bool]
) -> dict[str, float | int]:
    """Include every outcome, with a separate failure share and linear quantiles."""
    data = np.asarray(values, dtype=float)
    if data.ndim != 1 or not data.size or not np.isfinite(data).all():
        raise ValueError("expected a nonempty series of finite numbers")
    if data.size != len(passed) or not all(
        isinstance(x, (bool, np.bool_)) for x in passed
    ):
        raise ValueError("expected one boolean verdict per sample")
    p10, p50, p90 = np.percentile(data, (10, 50, 90))
    return dict(
        count=len(data),
        mean=float(data.mean()),
        p10=float(p10),
        p50=float(p50),
        p90=float(p90),
        failure_share=sum(not x for x in passed) / len(passed),
    )
