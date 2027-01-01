"""Create, interrupt and resume sampled studies from the same YAML."""

import json
import subprocess
import sys

import pytest
import yaml
from pydantic import ValidationError

from simkit.study import cli
from simkit.study.config import StudyConfig, build_definition, load_study_config
from simkit.study.identity import digest_of, mint_candidate_id
from simkit.study.sampling import SamplingStrategy
from simkit.study.store import StudyStore

from .conftest import GRID_STUDY_ID, GRID_VAR, write_grid_config


def sampled(tmp_path):
    config = yaml.safe_load(write_grid_config(tmp_path).read_text())
    del config["grid"]
    config["sampling"] = {
        "variables": [[GRID_VAR, 1000, 6000]],
        "samples": 8,
        "seed": 191,
        "method": "latin",
    }
    return config


def test_grid_stores_remain_compatible(tmp_path):
    path = write_grid_config(tmp_path)
    raw = yaml.safe_load(path.read_text())
    del raw["package"]
    raw["policy"]["partial_coverage"] = "keep-for-boundary"
    raw["policy"]["objectives"][0]["penalty_threshold"] = None
    assert load_study_config(path).semantic_fingerprint() == digest_of(raw)


@pytest.mark.parametrize("method", ["random", "latin"])
def test_definition_matches_python_api(tmp_path, prepared, method):
    raw = sampled(tmp_path)
    raw["sampling"]["method"] = method
    model = StudyConfig.model_validate(raw)
    definition = build_definition(model, prepared)
    expected = SamplingStrategy(**raw["sampling"])
    assert list(definition.strategy.propose("x")) == list(expected.propose("x"))
    assert definition.strategy.config_fingerprint() == expected.config_fingerprint()
    for _, point in expected.propose("x"):
        assert definition.validate_proposal(point) == point | raw["fixed"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("samples", 0),
        ("samples", True),
        ("samples", "8"),
        ("seed", -1),
        ("seed", False),
        ("variables", []),
        ("variables", [["x", True, 3]]),
        ("variables", [["x", 0, float("inf")]]),
        ("variables", [["x", 1, 1]]),
        ("variables", [["x", 0, 1], ["x", 1, 2]]),
        ("variables", [["", 0, 1]]),
        ("method", "lhs"),
        ("typo", 1),
    ],
)
def test_refuse_bad_sampling(tmp_path, field, value):
    raw = sampled(tmp_path)
    raw["sampling"][field] = value
    with pytest.raises(ValidationError):
        StudyConfig.model_validate(raw)


def test_grid_exclusion_and_fixed_overlap(tmp_path):
    raw = sampled(tmp_path)
    for invalid in [
        raw | {"grid": []},
        raw | {"sampling": None},
        raw | {"fixed": {GRID_VAR: 123.0}},
    ]:
        with pytest.raises(ValidationError):
            StudyConfig.model_validate(invalid)


def test_fingerprint_includes_sampling_and_order(tmp_path):
    raw = sampled(tmp_path)
    s = raw["sampling"]
    s["variables"].append(["other", 0.0, 1.0])

    def fp(**edit):
        return StudyConfig.model_validate(
            raw | {"sampling": s | edit}
        ).semantic_fingerprint()

    assert (
        len(
            {
                fp(),
                fp(seed=192),
                fp(samples=9),
                fp(method="random"),
                fp(variables=s["variables"][::-1]),
            }
        )
        == 5
    )


def test_crash_resume_and_seed_change(tmp_path):
    raw = sampled(tmp_path)
    config = tmp_path / "sample.yaml"
    config.write_text(yaml.safe_dump(raw))
    store = tmp_path / "cases.db"
    args = ["--config", str(config), "--store", str(store)]
    assert cli.main(["create", *args]) == 0
    mid = mint_candidate_id(GRID_STUDY_ID, 3)
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "simkit.study.cli",
            "run",
            *args,
            "--crash-at",
            "before_commit:" + mid,
        ],
        check=False,
    )
    assert r.returncode == 137
    assert cli.main(["resume", *args]) == 0
    cases = list(StudyStore(store).ordered_cases())
    assert len(cases) == 8
    actual = [json.loads(c["inputs_json"])[GRID_VAR] for c in cases]
    assert actual == [
        p[GRID_VAR]
        for _, p in SamplingStrategy(**raw["sampling"]).propose(GRID_STUDY_ID)
    ]
    assert cli.main(["resume", *args]) == 0
    raw["sampling"]["seed"] += 1
    config.write_text(yaml.safe_dump(raw))
    assert cli.main(["resume", *args]) != 0


def test_sample_budget_is_a_prefix(tmp_path, prepared):
    raw = sampled(tmp_path)
    raw["budget"] = 3
    definition = build_definition(StudyConfig.model_validate(raw), prepared)
    all_cases = list(SamplingStrategy(**raw["sampling"]).propose("id"))
    assert list(definition.strategy.propose("id")) == all_cases[:3]


def test_replay_pins_numpy_version(tmp_path, monkeypatch):
    from simkit.study import sampling

    model = StudyConfig.model_validate(sampled(tmp_path))
    before = model.semantic_fingerprint()
    monkeypatch.setattr(sampling.np, "__version__", "changed")
    assert model.semantic_fingerprint() != before
