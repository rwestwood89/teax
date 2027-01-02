"""Battery TEA module registry."""

from simkit.core.registry_builder import create_registry

from .modules import (
    ConfigureBatteryModule,
    CostCalculatorModule,
    ProjectAnalyzerModule,
    RateDataModule,
    SimplePerformanceSimModule,
    SynchronousSimModule,
)
from .modules.ac_storage import ACStorageModule


def create_battery_registry():
    """Create registry with all battery TEA modules.

    Module types are mapped to YAML-friendly names (without "Module" suffix).
    """
    return create_registry(
        [
            ACStorageModule,
            RateDataModule,
            ConfigureBatteryModule,
            SimplePerformanceSimModule,
            CostCalculatorModule,
            ProjectAnalyzerModule,
            SynchronousSimModule,
        ],
        module_type_override={
            ACStorageModule: "ACStorage",
            RateDataModule: "RateData",
            ConfigureBatteryModule: "ConfigureBattery",
            SimplePerformanceSimModule: "SimplePerformanceSim",
            CostCalculatorModule: "CostCalculator",
            ProjectAnalyzerModule: "ProjectAnalyzer",
            SynchronousSimModule: "SynchronousSim",
        },
    )


def linear_demo_schema_types() -> list[type]:
    """Register the entry, channel and wrapped exit types of demo_linear_alt.yaml."""
    from pydantic import RootModel
    from simkit.config.schema import FinancialResults

    from . import schemas

    return [
        schemas.Geography,
        schemas.LoadProfile8760,
        schemas.RateInfo,
        schemas.BatteryConfig,
        schemas.BatteryTelemetry8760,
        schemas.CostBreakdown,
        schemas.RateInfoOutput,
        schemas.BatteryConfigOutput,
        schemas.BatteryTelemetry8760Output,
        schemas.CostBreakdownOutput,
        RootModel[FinancialResults],
    ]
