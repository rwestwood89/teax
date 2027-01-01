"""Compare interrupted and uninterrupted runs and reject altered continuation data."""

import sqlite3
from dataclasses import replace

import pytest

from simkit.core.series import Clock, Series, StepError, StepPlan, StepState, run_steps
from simkit.core.series_record import run_recorded_steps


@pytest.fixture
def plan():
    return StepPlan(
        "Stores",
        3600,
        ("supply", "load"),
        ("factor",),
        (("prior", "stored"), ("mirror", "lag")),
        ("stored", "lag"),
        ("net",),
    )


def exchange(supply, load, factor, prior, mirror):
    net = (supply - load) * factor
    return {"stored": mirror + net, "lag": prior, "net": net}


@pytest.fixture
def case(tmp_path, plan):
    start = Clock("clock", 3600, first=21)
    return {
        "path": tmp_path / "run.sqlite",
        "plan": plan,
        "step": exchange,
        "samples": {
            "supply": Series(start, [2, 4, 6, 5, 2, 0, 4]),
            "load": Series(start, [1] * 7),
        },
        "fixed": {"factor": 0.5},
        "initial": {"prior": 0, "mirror": 1},
        "implementation": "module-1",
        "block_size": 3,
    }


def run(case, **change):
    return run_recorded_steps(**(case | change))


def interrupted(case):
    calls = []

    def fail(**kwargs):
        calls.append(kwargs)
        if len(calls) == 5:
            raise ArithmeticError
        return exchange(**kwargs)

    with pytest.raises(StepError, match="interval 25"):
        run(case, step=fail)
    assert len(calls) == 5


def test_resume_replays_only_the_incomplete_suffix(case):
    uninterrupted = run_steps(
        **{k: case[k] for k in ("plan", "step", "samples", "fixed", "initial")}
    )
    interrupted(case)
    calls = []

    def counted(**kwargs):
        calls.append(kwargs)
        return exchange(**kwargs)

    result = run(case, step=counted, block_size=2)
    assert result == uninterrupted
    assert [row["supply"] for row in calls] == [5, 2, 0, 4]
    assert run(case, step=counted, block_size=50) == uninterrupted
    assert len(calls) == 4
    assert result.next_state.clock.first == 28


def test_totals_use_all_samples_not_rounded_chunk_sums(case):
    clock = Clock("day", 3600)
    inputs = {"supply": Series(clock, [1e16, 1, -1e16]), "load": Series(clock, [0] * 3)}
    result = run(case, samples=inputs, fixed={"factor": 1}, block_size=2)
    assert result.totals["net"] == 1


@pytest.mark.parametrize(
    "field",
    [
        "past",
        "future",
        "axis",
        "first",
        "length",
        "fixed",
        "initial",
        "plan",
        "implementation",
    ],
)
def test_changed_identity_stops_before_call(case, field):
    interrupted(case)
    fresh = {}
    if field in ("past", "future", "axis", "first", "length"):
        source = case["samples"]
        values = list(source["supply"].values)
        if field in ("past", "future"):
            values[0 if field == "past" else -1] += 1
        clock = Clock(
            "other" if field == "axis" else "clock",
            3600,
            22 if field == "first" else 21,
        )
        end = 6 if field == "length" else 7
        fresh["samples"] = {
            "supply": Series(clock, values[:end]),
            "load": Series(clock, [1] * end),
        }
    elif field == "fixed":
        fresh[field] = {"factor": 1}
    elif field == "initial":
        fresh[field] = {"prior": -0.0, "mirror": 1}
    elif field == "plan":
        fresh[field] = replace(case[field], name="Alternative")
    else:
        fresh[field] = "module-2"
    with pytest.raises(ValueError, match="identity"):
        run(case, step=lambda **kw: pytest.fail("called"), **fresh)
    assert run(case).next_state.clock.first == 28


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM blocks WHERE start=6",
        "DELETE FROM blocks WHERE start=3",
        "UPDATE blocks SET payload=zeroblob(length(payload)) WHERE start=0",
        "UPDATE blocks SET count=2 WHERE start=3",
        "UPDATE blocks SET start=7 WHERE start=6",
        "UPDATE blocks SET payload=(SELECT payload FROM blocks WHERE start=0) WHERE start=3",
        "UPDATE run SET completed=0",
        "UPDATE run SET identity='changed'",
    ],
)
def test_damage_refused_even_on_finished_run(case, query):
    run(case)
    with sqlite3.connect(case["path"]) as db:
        db.execute(query)
    db.close()
    with pytest.raises(ValueError):
        run(case, step=lambda **kw: pytest.fail("called"))


@pytest.mark.parametrize(
    "bad",
    [
        {"implementation": ""},
        {"implementation": None},
        {"block_size": 0},
        {"block_size": True},
        {"step": None},
        {"initial": {}},
        {"fixed": {"factor": float("inf")}},
    ],
)
def test_invalid_arguments_leave_no_record(case, bad):
    with pytest.raises((TypeError, ValueError)):
        run(case, **bad)
    assert not case["path"].exists()


def test_check_foreign_tables(case):
    with sqlite3.connect(case["path"]) as db:
        db.execute("CREATE TABLE precious(data TEXT)")
    db.close()
    original = case["path"].read_bytes()
    with pytest.raises(ValueError, match="schema"):
        run(case)
    assert original == case["path"].read_bytes()


def test_accept_matching_start_state_only(case):
    clock = case["samples"]["supply"].clock
    s = StepState(case["plan"], clock, case["initial"])
    assert run(case, initial=s) == run(case)
    with pytest.raises(ValueError, match="continuation"):
        run(case, initial=replace(s, clock=replace(clock, first=20)))


def test_database_is_locked_only_during_active_call(case):
    def concurrent(**kwargs):
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            run(case)
        return exchange(**kwargs)

    assert run(case, step=concurrent) == run(case)


def test_stop_without_teardown_before_a_block_commits(case):
    import os
    import subprocess
    import sys
    from pathlib import Path

    # A second interpreter exits inside the second block. Neither the runner
    # nor the database connection gets to clean up that call.
    env = os.environ.copy()
    env["PYTHONPATH"] = (
        str(Path(__file__).resolve().parents[3])
        + os.pathsep
        + env.get("PYTHONPATH", "")
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os,sys
from pathlib import Path
from simkit.core.series import Clock,Series,StepPlan
from simkit.core.series_record import run_recorded_steps
def step(x):
    if x==3:
        os._exit(48)
    return {"y":2*x}
run_recorded_steps(Path(sys.argv[1]),StepPlan("Double",60,("x",),(),(),(),("y",)),step,
    {"x":Series(Clock("sim",60),range(7))},{},{},implementation="double",block_size=2)
""",
            str(case["path"]),
        ],
        env=env,
        check=False,
    )
    assert result.returncode == 48
    calls = []

    def resume(x):
        calls.append(x)
        return {"y": 2 * x}

    output = run(
        case,
        plan=StepPlan("Double", 60, ("x",), (), (), (), ("y",)),
        step=resume,
        samples={"x": Series(Clock("sim", 60), range(7))},
        initial={},
        fixed={},
        implementation="double",
        block_size=4,
    )
    assert calls == [2, 3, 4, 5, 6]
    assert output.totals["y"] == 42


def test_refuse_sqlite_temporary_database(case):
    with pytest.raises(ValueError, match="regular file"):
        run(case, path=":memory:")


def test_block_cannot_move_to_equal_length_run_with_different_inputs(case, tmp_path):
    run(case)
    other = tmp_path / "other.sqlite"
    run(case, path=other, fixed={"factor": 2})
    with sqlite3.connect(other) as source:
        block = source.execute("SELECT * FROM blocks WHERE start=0").fetchone()
    source.close()
    with sqlite3.connect(case["path"]) as db:
        db.execute("INSERT OR REPLACE INTO blocks VALUES (?,?,?,?)", block)
    db.close()
    with pytest.raises(ValueError, match="block at offset 0"):
        run(case)
