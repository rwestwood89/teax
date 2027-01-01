"""Summary files preserve the case denominator and verified numeric evidence."""

import json
from collections import Counter

import pytest
import yaml
from pydantic import ValidationError

from simkit.study import cli
from simkit.study.config import StudyConfig
from simkit.study.query import StudyQuery
from simkit.study.summary import aggregate, summarize_store

from . import test_query
from .conftest import COST_CH, FIXTURE_DIR, GRID_VAR, write_grid_config

summary_cases = test_query.built_store


def test_failures_and_headlines_remain_separate(summary_cases):
    cases = StudyQuery(summary_cases, FIXTURE_DIR).cases()
    summary = summarize_store(summary_cases, [COST_CH])
    full = summary["completed_satisfied_outputs"][COST_CH]
    assert full == aggregate(
        [
            c.outputs.get(COST_CH)
            for c in cases
            if c.state == "completed" and c.headline == "satisfied"
        ]
    )
    assert summary["cases"] == len(cases)
    assert summary["states"] == Counter(c.state for c in cases)
    assert summary["headlines"]["violated"] > 0
    assert summary["headlines"]["indeterminate"] > 0
    assert summary["headlines"]["not_assessed"] > 0
    assert summary["headlines"]["no_evidence"] == summary["states"]["execution_failed"]
    assert sum(summary["headlines"].values()) == len(cases)
    stats = summary["outputs"][COST_CH]
    assert stats["missing"] == sum(COST_CH not in c.outputs for c in cases)
    assert stats["count"] + stats["missing"] + stats["nonfinite"] == len(cases)
    assert summary["violation_share"] == summary["headlines"]["violated"] / len(cases)


def test_bad_evidence_is_not_aggregated(summary_cases):
    digest = next(iter(summary_cases.referenced_digests()))
    (summary_cases.artifacts_dir / f"{digest}.json").write_text("{}")
    with pytest.raises(ValueError, match="digest"):
        summarize_store(summary_cases, [COST_CH])


def test_incomplete_numeric_output():
    assert aggregate([None, float("inf"), float("nan")]) == {
        "missing": 1,
        "nonfinite": 2,
        "count": 0,
        "mean": None,
        "p10": None,
        "p50": None,
        "p90": None,
    }
    stats = aggregate([1.0, 2.0, 3.0, None, float("-inf")])
    assert stats["count"] == 3
    assert stats["mean"] == stats["p50"] == 2.0
    assert stats["p10"] == pytest.approx(1.2)
    assert stats["p90"] == pytest.approx(2.8)


@pytest.mark.parametrize("sampled", [True, False])
def test_persist_and_resume(sampled, tmp_path):
    path = write_grid_config(tmp_path)
    raw = yaml.safe_load(path.read_text())
    raw["summary_outputs"] = [COST_CH]
    if sampled:
        del raw["grid"]
        raw["sampling"] = {
            "variables": [[GRID_VAR, 1000, 5000]],
            "method": "latin",
            "seed": 3,
            "samples": 6,
        }
    path.write_text(yaml.safe_dump(raw))
    db = tmp_path / "run.db"
    args = ["--config", str(path), "--store", str(db)]
    assert cli.main(["create", *args]) == 0
    assert cli.main(["run", *args]) == 0
    report = tmp_path / "run.db.summary.json"
    content = report.read_bytes()
    data = json.loads(content)
    assert data["cases"] == data["outputs"][COST_CH]["count"] == (6 if sampled else 3)
    assert data["outputs"][COST_CH]["mean"] == 3000.0
    assert data["headlines"]["violated"] > 0
    assert data["identity"]["study_id"] == raw["study_id"]
    report.unlink()
    assert cli.main(["resume", *args]) == 0
    assert report.read_bytes() == content


def test_disabled_by_default(tmp_path):
    path = write_grid_config(tmp_path)
    db = tmp_path / "store.db"
    assert cli.main(["run", "--config", str(path), "--store", str(db)]) == 0
    assert not (tmp_path / "store.db.summary.json").exists()


def test_invalid_summary_fields(tmp_path):
    path = write_grid_config(tmp_path)
    raw = yaml.safe_load(path.read_text())
    for outputs in [[""], [COST_CH, COST_CH]]:
        with pytest.raises(ValidationError):
            StudyConfig.model_validate(raw | {"summary_outputs": outputs})
    path.write_text(yaml.safe_dump(raw | {"summary_outputs": ["typo"]}))
    with pytest.raises(ValueError, match="summary"):
        cli.main(["create", "--config", str(path), "--store", str(tmp_path / "s.db")])


def test_extreme_finite_values_have_finite_statistics():
    large = 1.7e308
    assert aggregate([large, large])["mean"] == large
    assert aggregate([-large, large])["p50"] == 0


def test_no_partial_publication_and_lease_recovery(tmp_path, monkeypatch):
    path = write_grid_config(tmp_path)
    raw = yaml.safe_load(path.read_text())
    raw["summary_outputs"] = [COST_CH]
    path.write_text(yaml.safe_dump(raw))
    db = tmp_path / "saved.db"
    args = ["--config", str(path), "--store", str(db)]

    def interrupt(*args):
        raise OSError("interrupted write")

    with monkeypatch.context() as m:
        m.setattr(cli, "write_summary", interrupt)
        with pytest.raises(OSError, match="interrupted write"):
            cli.main(["run", *args])
    assert not (tmp_path / "saved.db.summary.json").exists()
    assert cli.main(["resume", *args]) == 0
    assert json.loads((tmp_path / "saved.db.summary.json").read_text())["cases"] == 3


def test_unconstrained_and_missing_verdict_are_distinct(summary_cases):
    from simkit.study.identity import canonical_bytes, digest_of

    # Replace the responses in a private fixture with empty constraint
    # evidence, keeping the execution failures and their lack of evidence.
    for case in summary_cases.ordered_cases():
        original = case["evidence_digest"]
        if original is None:
            continue
        body = json.loads(
            (summary_cases.artifacts_dir / f"{original}.json").read_text()
        )
        body.update(responses={}, report=None)
        sha = digest_of(body)
        (summary_cases.artifacts_dir / f"{sha}.json").write_bytes(canonical_bytes(body))
        summary_cases.conn.execute(
            "UPDATE cases SET evidence_digest=? WHERE candidate_id=?",
            (sha, case["candidate_id"]),
        )
    stats = summarize_store(summary_cases, [COST_CH])
    assert stats["violation_share"] is None
    assert stats["reported_cases"] == 0
    assert stats["headlines"]["unconstrained"] > 0
    assert stats["headlines"]["no_evidence"] > 0
    assert stats["completed_satisfied_outputs"][COST_CH]["count"] == 0
