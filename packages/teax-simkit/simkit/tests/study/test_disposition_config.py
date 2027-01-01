"""The CLI can retain feasibility judgments without defining an objective."""

import json

import pytest
import yaml

from simkit.study import cli
from simkit.study.config import StudyConfig, build_definition

from .conftest import COST_CH, write_grid_config


def test_disposition_policy_round_trip(tmp_path, capsys):
    path = write_grid_config(tmp_path, budgets=[1000.0, 6000.0])
    raw = yaml.safe_load(path.read_text())
    raw["policy"] = {"name": "disposition/v1"}
    raw["summary_outputs"] = [COST_CH]
    path.write_text(yaml.safe_dump(raw))
    args = ["--config", str(path), "--store", str(tmp_path / "run.db")]
    assert cli.main(["run", *args]) == 0
    capsys.readouterr()
    for disposition, headline in [
        ("infeasible", "violated"),
        ("feasible", "satisfied"),
    ]:
        assert cli.main(["inspect", *args, "--disposition", disposition]) == 0
        case = json.loads(capsys.readouterr().out)
        assert case["headline"] == headline
        assert case["disposition"] == disposition
    report = json.loads((tmp_path / "run.db.summary.json").read_text())
    assert report["outputs"][COST_CH]["count"] == 2
    assert report["completed_satisfied_outputs"][COST_CH]["count"] == 1


@pytest.mark.parametrize(
    "option",
    [
        {"objectives": [{"output": COST_CH, "role": "minimize"}]},
        {"response_roles": {"field": "objective"}},
        {"partial_coverage": "feed-strategy"},
    ],
)
def test_no_silently_ignored_policy_options(tmp_path, prepared, option):
    raw = yaml.safe_load(write_grid_config(tmp_path).read_text())
    raw["policy"] = {"name": "disposition/v1"} | option
    with pytest.raises(ValueError, match="disposition/v1"):
        build_definition(StudyConfig.model_validate(raw), prepared)
