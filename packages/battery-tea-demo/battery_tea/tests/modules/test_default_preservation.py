"""Only absent design choices should be inferred."""

from battery_tea import schemas
from battery_tea.defaults import default_design_prefs
from battery_tea.modules.battery_config import ConfigureBatteryModule
from battery_tea.modules.rate_data import RateDataModule


def test_nondefault_geography_survives_validation():
    geo = schemas.Geography(country="US", region="CA", timezone="UTC", currency="CAD")
    assert RateDataModule().validate_and_fill_default(geo).geography == geo


def test_explicit_design_preference_is_preserved(load_profile_flat, rate_info_synth):
    module = ConfigureBatteryModule()
    args = (load_profile_flat, rate_info_synth)
    assert (
        module.validate_and_fill_default(*args).design_prefs == default_design_prefs()
    )
    choice = default_design_prefs().model_copy(
        update={"target_peak_shaving_hours": 6.25}
    )
    assert module.validate_and_fill_default(*args, choice).design_prefs == choice
