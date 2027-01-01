"""Run manual mode against the real pipeline inputs without writing into the checkout."""

import json
import runpy
import shutil
from pathlib import Path

from simkit.config import schema

from battery_tea import schemas


def test_manual_mode_notebook(tmp_path, monkeypatch):
    package = Path(__file__).resolve().parents[2]
    notebook = json.loads((package / "notebooks/manual_mode_demo.ipynb").read_text())
    fixtures = Path("battery_tea/tests/fixtures")
    shutil.copytree(package / fixtures, tmp_path / fixtures)
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "manual_mode.py"
    script.write_text(
        "\n\n".join(
            "".join(cell["source"])
            for cell in notebook["cells"]
            if cell["cell_type"] == "code"
        )
    )
    namespace = runpy.run_path(str(script), run_name="__main__")
    assert len(namespace["telemetry"].soc_kwh) == 8760
    out = tmp_path / "notebooks/outputs/manual_mode"
    assert (
        schemas.BatteryConfig.model_validate_json(
            (out / "battery_config.json").read_text()
        )
        == namespace["battery_config"]
    )
    assert (
        schema.FinancialResults.model_validate_json(
            (out / "financial_results.json").read_text()
        )
        == namespace["financial_results"]
    )
    assert {p.name for p in out.iterdir()} == {
        "rate_info_manual.json",
        "battery_config.json",
        "cost_breakdown.json",
        "financial_results.json",
    }


def test_linear_demo_schema_types_cover_persisted_outputs(tmp_path):
    from simkit.core.pipeline import execute_pipeline

    from battery_tea import create_battery_registry, linear_demo_schema_types

    result = execute_pipeline(
        Path(__file__).parent / "fixtures/pipeline_configs/demo_linear_alt.yaml",
        output_dir=tmp_path,
        registry=create_battery_registry(),
        custom_schema_types=linear_demo_schema_types(),
    )
    folder = tmp_path / result.manifest.run_directory
    assert len(result.outputs["telemetry"].root.soc_kwh) == 8760
    assert (folder / "provenance.json").exists()
    assert len(result.manifest.artifacts) == 5
    for output in result.manifest.artifacts:
        assert (folder / output.relative_path).is_file()
