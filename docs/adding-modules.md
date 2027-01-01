# Add a typed pipeline module

Start with [ToyDoublerModule](../packages/teax-simkit/simkit/tests/core/toy_modules.py) and its [working YAML](../packages/teax-simkit/simkit/tests/fixtures/pipeline_configs/toy_linear.yaml). The example accepts one scalar and publishes one scalar wrapped in a Pydantic root model.

## Define the boundary

1. Define Pydantic input and output models. Document units and reject values outside the calculation's domain. Type the class as ModuleBase[Inputs, Outputs]. Give it a name and version. Change the version when the meaning of an output changes.
2. Declare the actual incoming fields in validate_and_fill_default. Apply defaults only to missing values and return a validated input model. Preserve explicit zero when it is valid.
3. Give run the same incoming arguments. Call validation and return ModuleResult(data=...) with an instance of the declared output type. Keep file reads and writes at the pipeline boundary.
4. Use MultiOutput for separate channels. A single RootModel[float] remains wrapped on its channel. A downstream float binding reads its root field. See [primitive routing](rootmodel-and-primitives.md).

## Register and connect

Use create_registry([MyModule]) from simkit.core.registry_builder to build a PipelineModuleRegistry. The builder reads the class's type arguments and creates a descriptor with a factory, input and output types and version. Inspect the descriptor in a test. Supply the registry to execute_pipeline. The YAML module_type defaults to the class name. Use module_type_override only when the public name differs.

In the YAML, give the module a unique key. Bind each required input to a typed source channel or a field on one. Give each output channel one producer. Add the desired channels and filenames to ExitPoint. Keep manifest.json and provenance.json free for run records.

Pass additional Pydantic entry and output classes in custom_schema_types. The default router writes custom classes as JSON. An explicit router must have its own output handlers. Put input fixtures next to the spec or adjust the relative paths in EntryPoint.

## Check the result

Use the [framework example](../packages/teax-simkit/README.md) to run the fixture manually. Check returned values, output filenames, artifact types and module versions. In tests cover an omitted default, a supplied alternative, invalid data, one hand-computed result and a pipeline that binds the wrong type. For an added channel, check the manifest record and persisted value.

From the repository root in the installed development environment, run the relevant tests and your new fixture.

```bash
uv run --no-sync pytest packages/teax-simkit/simkit/tests/core/test_registry_builder.py packages/teax-simkit/simkit/tests/core/test_pipeline_validator_exit.py packages/teax-simkit/simkit/tests/test_toy_pipeline.py
```
