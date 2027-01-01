"""Evidence checks agree on case state, exact artifact bytes and originating package."""

import json

import pytest

from simkit.study import cli
from simkit.study.identity import canonical_bytes, digest_of
from simkit.study.policy import DispositionPolicy
from simkit.study.query import StudyQuery
from simkit.study.summary import summarize_store

from .conftest import FIXTURE_DIR, NamedFaultEvaluator, run_study, write_grid_config


@pytest.fixture
def store(tmp_path, prepared):
    s = run_study(
        tmp_path, prepared, NamedFaultEvaluator(prepared), DispositionPolicy()
    )
    try:
        yield s
    finally:
        s.close()


def first(store):
    row = next(row for row in store.ordered_cases() if row["state"] == "completed")
    return row["candidate_id"], store.artifacts_dir / (row["evidence_digest"] + ".json")


def test_query_rechecks_saved_bytes_for_each_call(store):
    query = StudyQuery(store, FIXTURE_DIR)
    assert query.cases()
    candidate, path = first(store)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="digest") as issue:
        query.cases(state="execution_failed")
    assert candidate in str(issue.value)


@pytest.mark.parametrize(
    "change,reason",
    [
        ("identity", "execution identity"),
        ("missing", "missing"),
        ("absent", "missing"),
        ("wrong-name", "invalid evidence digest"),
        ("blob", "invalid evidence digest"),
        ("mutated", "digest mismatch"),
        ("unexpected", "unexpected evidence"),
    ],
)
def test_consumers_agree_on_damaged_cases(store, change, reason):
    candidate, path = first(store)
    digest = path.stem
    if change == "identity":
        obj = json.loads(path.read_bytes())
        obj["provenance"]["executable_fingerprint"] = "elsewhere"
        digest = digest_of(obj)
        (store.artifacts_dir / (digest + ".json")).write_bytes(canonical_bytes(obj))
    elif change == "missing":
        digest = None
    elif change == "absent":
        digest = "0" * 64
    elif change == "wrong-name":
        digest = "not-a-digest"
    elif change == "blob":
        digest = b"a" * 64
    elif change == "mutated":
        path.write_bytes(b"{}")
    elif change == "unexpected":
        candidate = next(
            row["candidate_id"]
            for row in store.ordered_cases()
            if row["state"] == "execution_failed"
        )
    store.conn.execute(
        "UPDATE cases SET evidence_digest=? WHERE candidate_id=?", (digest, candidate)
    )
    for read in (
        lambda: StudyQuery(store, FIXTURE_DIR).cases(),
        lambda: summarize_store(store, []),
    ):
        with pytest.raises(ValueError, match=reason) as e:
            read()
        assert candidate in str(e.value)


def test_cli_returns_no_json_when_one_case_is_invalid(tmp_path, capsys):
    config = write_grid_config(tmp_path, budgets=[1000.0, 4000.0, 6000.0])
    args = ["--config", str(config), "--store", str(tmp_path / "study.db")]
    assert cli.main(["run", *args]) == 0
    capsys.readouterr()
    path = next((tmp_path / "artifacts").glob("*.json"))
    path.write_bytes(path.read_bytes() + b" ")
    assert cli.main(["inspect", *args]) == 1
    report = capsys.readouterr()
    assert not report.out
    assert "digest mismatch" in report.err


def test_deduplication_refuses_an_existing_corrupt_artifact(store):
    _, path = first(store)
    evidence = json.loads(path.read_bytes())
    path.write_bytes(b"{}")
    store.acquire_lease()
    try:
        with pytest.raises(ValueError, match="digest mismatch"):
            store.commit_case(
                candidate_id="repeat",
                proposal_id="proposal",
                attempt_id="retry",
                state="completed",
                inputs={},
                evidence_json=evidence,
            )
    finally:
        store.release_lease()
    assert not store.has_case("repeat")
    assert path.read_bytes() == b"{}"


def test_study_reader_cannot_create_or_change_study(tmp_path, store):
    import sqlite3
    from contextlib import closing

    from simkit.study.store import StudyReader

    path = tmp_path / "no such ?#%.db"
    with pytest.raises(sqlite3.OperationalError):
        StudyReader(path)
    assert not path.exists()
    # Committed WAL rows must still be visible to a second connection.
    with closing(StudyReader(store.db_path)) as reader:
        assert reader.ordered_cases() == store.ordered_cases()
        assert reader.referenced_digests() == store.referenced_digests()
        assert StudyQuery(reader, FIXTURE_DIR).cases()
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.conn.execute("DELETE FROM cases")
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE data(n)")
    with closing(StudyReader(path)) as reader:
        assert reader.conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_inspect_unrelated_sqlite_leaves_it_intact(tmp_path, capsys):
    import sqlite3
    from contextlib import closing

    config = write_grid_config(tmp_path)
    path = tmp_path / "other.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE unrelated(n)")
    before = path.read_bytes()
    assert cli.main(["inspect", "--config", str(config), "--store", str(path)]) == 1
    assert path.read_bytes() == before
    result = capsys.readouterr()
    assert not result.out and "compatibility" in result.err
