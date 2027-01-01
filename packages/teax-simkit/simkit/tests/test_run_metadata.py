"""A persisted pipeline carries the same execution record as its caller receives."""

import json
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import pytest

from simkit.config.schema import Provenance
from simkit.core.pipeline import execute_pipeline
from simkit.core.registry_builder import create_registry
from simkit.io.output_router import create_default_router
from simkit.tests.core.toy_modules import ToyAdderModule, ToyDoublerModule, ToyInput

FIXTURES = Path(__file__).parent / "fixtures"


def spec(folder, name="added.json"):
    path = folder / "pipeline.yaml"
    text = (FIXTURES / "pipeline_configs/toy_linear.yaml").read_text()
    path.write_text(
        text.replace("../toy_input.json", "toy_input.json").replace("added.json", name)
    )
    return path


def run(path, folder, **options):
    return execute_pipeline(
        path,
        folder,
        registry=create_registry([ToyAdderModule, ToyDoublerModule]),
        custom_schema_types=[ToyInput],
        **options,
    )


def test_pipeline_persists_execution_context(tmp_path, monkeypatch):
    path = spec(tmp_path)
    monkeypatch.setenv("PYRONDO_INPUT_DIR", str(FIXTURES))
    start = datetime.now(timezone.utc)
    result = run(path, tmp_path / "runs")
    folder = tmp_path / "runs" / result.manifest.run_directory
    record = Provenance.model_validate_json((folder / "provenance.json").read_text())
    assert record == result.provenance
    assert record.python_version == platform.python_version()
    assert record.python_implementation == platform.python_implementation()
    assert start <= record.recorded_at <= datetime.now(timezone.utc)
    for package in (
        "numpy",
        "pandas",
        "pydantic",
        "pyarrow",
        "PyYAML",
        "python-dotenv",
    ):
        assert record.dependency_versions[package] == version(package)
    assert record.module_versions == result.module_versions
    assert record.feature_flags == {
        "custom_registry": True,
        "custom_schema_types": True,
        "custom_output_router": False,
        "in_memory": False,
    }
    assert result.outputs["added"].root == 42
    # A literal file next to the YAML takes precedence over the input directory.
    (tmp_path / "toy_input.json").write_text(json.dumps({"value": 12}))
    other = run(path, tmp_path / "runs")
    assert other.outputs["added"].root == 46
    assert other.provenance.config_hash == record.config_hash


def test_in_memory_keeps_record_without_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("PYRONDO_INPUT_DIR", str(FIXTURES))
    monkeypatch.chdir(tmp_path)
    result = run(
        spec(tmp_path),
        tmp_path / "runs",
        output_router=create_default_router(in_memory=True),
    )
    assert result.provenance.feature_flags["in_memory"]
    assert result.provenance.feature_flags["custom_output_router"]
    assert list(tmp_path.iterdir()) == [tmp_path / "pipeline.yaml"]


@pytest.mark.parametrize(
    "filename", ["manifest.json", "provenance.json", "PROVENANCE.json"]
)
def test_metadata_names_are_reserved_before_writing_outputs(tmp_path, filename):
    with pytest.raises(ValueError, match="reserved"):
        run(spec(tmp_path, filename), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_legacy_provenance_can_be_read_without_guessing_versions():
    old = Provenance.model_validate(
        {"notes": None, "config_hash": "previous", "module_versions": {}}
    )
    assert old.dependency_versions == {} and old.feature_flags == {}
    assert old.recorded_at is None and old.python_version is None


def test_missing_distribution_metadata_is_explicit(tmp_path, monkeypatch):
    from simkit.core import provenance

    def unavailable(package):
        if package == "pyarrow":
            raise provenance.PackageNotFoundError(package)
        return version(package)

    monkeypatch.setattr(provenance, "version", unavailable)
    monkeypatch.setenv("PYRONDO_INPUT_DIR", str(FIXTURES))
    result = run(spec(tmp_path), tmp_path / "out")
    assert result.provenance.dependency_versions["pyarrow"] is None
    assert result.provenance.dependency_versions["pandas"] == version("pandas")
