# TEAx simulation framework

Use a YAML pipeline for one run of a set of typed modules. The executor resolves the channel graph and runs modules in dependency order. Use a [study](../../docs/evaluation-and-study.md) to evaluate alternatives on a sealed package, or [fixed steps](../../docs/fixed-step.md) to advance a state over time.

## Run a small pipeline

From the checkout root with both packages installed, run the example below or use the test suite.

```bash
uv run --no-project --with-editable ./packages/teax-simkit --with pytest pytest -q packages/teax-simkit/simkit/tests/test_toy_pipeline.py
```

The [fixture](simkit/tests/fixtures/pipeline_configs/toy_linear.yaml) reads a value of 10, doubles it and adds 22. It needs only the framework package. Run the following in a Python session at the checkout root.

```python
from pathlib import Path
from simkit.core.pipeline import execute_pipeline
from simkit.core.registry_builder import create_registry
from simkit.tests.core.toy_modules import ToyAdderModule, ToyDoublerModule, ToyInput

result = execute_pipeline(
    Path("packages/teax-simkit/simkit/tests/fixtures/pipeline_configs/toy_linear.yaml"),
    output_dir="outputs",
    registry=create_registry([ToyDoublerModule, ToyAdderModule]),
    custom_schema_types=[ToyInput],
)
assert result.outputs["added"].root == 42
print(Path(result.manifest.base_output_dir) / result.manifest.run_directory)
```

## Inspect the run

- [Configuration](simkit/config/pipeline_schema.py) describes each module's inputs and outputs. Entry files resolve relative to the YAML first, then under PYRONDO_INPUT_DIR or the default input directory.
- [Execution](simkit/core/pipeline_executor.py) passes typed values between channels. A module validates its inputs and fills missing defaults. See the [contribution guide](../../docs/adding-modules.md).
- [Output routing](simkit/io/output_router.py) writes the requested files in a fresh directory and records their channels in manifest.json.
- Direct calls to execute_pipeline return a run record. Disk runs also write provenance.json. It contains the configuration hash, module versions, Python implementation and version, UTC recording time, six dependency versions and four execution options for custom schemas, registry, output router and in-memory mode. Missing distribution metadata has a null version. Earlier records can be read without inferring absent fields.
- The configuration hash covers the parsed specification. Input file contents can change without changing this hash. Retain the input data separately. Study evidence uses a separate schema and persistence path.

## Work through the battery example by hand

Install the [battery demo](../battery-tea-demo/README.md) in the same environment. Start the notebook kernel with packages/battery-tea-demo as its working directory and run [manual mode](../battery-tea-demo/notebooks/manual_mode_demo.ipynb) in order. The notebook reads a load profile and a synthetic rate schedule, sizes storage, prices equipment, dispatches the battery and evaluates project finances. It saves four JSON files under notebooks/outputs/manual_mode.

[Battery defaults](../battery-tea-demo/battery_tea/defaults.py) and [fixtures](../battery-tea-demo/battery_tea/tests/fixtures/pipeline_configs/demo_linear_alt.yaml) belong to the demo. The pipeline does not read the historical scenario defaults in simkit/config/flags.py.
