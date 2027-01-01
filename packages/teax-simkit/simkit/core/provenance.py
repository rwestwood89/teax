"""Runtime information for direct pipeline runs."""

import platform
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version

from ..config.schema import Provenance

DISTRIBUTIONS = ("numpy", "pandas", "pydantic", "pyarrow", "PyYAML", "python-dotenv")


def runtime_record(
    *,
    config_hash: str,
    module_versions: dict[str, str],
    notes: str,
    output_folder: str | None,
    feature_flags: dict[str, bool],
) -> Provenance:
    dependencies = {}
    for distribution in DISTRIBUTIONS:
        try:
            dependencies[distribution] = version(distribution)
        except PackageNotFoundError:
            # A vendored import can work even if its distribution metadata is absent.
            dependencies[distribution] = None
    return Provenance(
        config_hash=config_hash,
        module_versions=module_versions,
        notes=notes,
        output_folder=output_folder,
        feature_flags=feature_flags,
        dependency_versions=dependencies,
        python_implementation=platform.python_implementation(),
        python_version=platform.python_version(),
        recorded_at=datetime.now(timezone.utc),
    )
