"""Model capabilities of HTTP air conditioners."""

import json
from typing import Any

import pytest
from aiointercept import aiointercept
from yarl import URL

from whirlpool.aircon import Control, FanSpeed, Mode
from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.capabilities import parse_aircon_capability_profile

from . import DATA_DIR


@pytest.fixture
def model() -> dict[str, Any]:
    with open(DATA_DIR / "capability_DDM_AIRCONDITIONER_AIRCONNECT_EMEA_V1.json") as f:
        return json.load(f)


async def test_aircon_capabilities(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    model: dict[str, Any],
) -> None:
    """The same account can contain appliances with and without a data model."""
    url = URL(backend_selector.device_data_model_url)
    aiointercept_mock.post(url, payload={"SAIDAIRCON1": model})
    assert await unconnected_manager.connect()
    first, second = unconnected_manager.aircons

    # These options are present even when the appliance is off.
    assert first.get_power_on() is False
    assert first.get_supported_modes() == {
        Mode.Cool,
        Mode.Fan,
        Mode.Heat,
        Mode.SixthSense,
    }
    assert first.get_supported_fan_speeds() == {
        FanSpeed.Off,
        FanSpeed.Auto,
        FanSpeed.Low,
        FanSpeed.Medium,
        FanSpeed.High,
    }
    assert first.get_supported_controls() == {
        Control.TurboMode,
        Control.EcoMode,
        Control.QuietMode,
        Control.Display,
        Control.HorizontalSwing,
    }

    # State alone does not establish which commands the model offers.
    assert second.get_sixthsense_mode() is True
    assert second.get_supported_modes() is None
    assert second.get_supported_fan_speeds() is None
    assert second.get_supported_controls() is None
    assert len(aiointercept_mock.requests[("POST", url)]) == 1
    assert (
        "POST",
        URL(backend_selector.appliance_command_url),
    ) not in aiointercept_mock.requests


async def test_only_options_offered_by_the_model(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    model: dict[str, Any],
) -> None:
    entry = model["personality"]["capability"][0]
    cycles = entry["Capability"]["AirConditionerCavity"]["SetCycle"]
    del cycles["Cavity_OpSetModeAcModeSixthSenseAuto"]
    features = entry["Features"]["Common"]
    features["TurboMode"]["Visible"] = False
    features["EcoMode"]["StateAttributes"] = None
    features["Swing"]["Payload"]["Enabled"] = {"Cavity_OpSetVertLouverSwing": "1"}
    attrs = {a["M2MAttributeName"]: a for a in model["dataModel"]["attributes"]}
    attrs["Cavity_OpSetMode"]["EnumValues"]["3"] = "Unknown"
    attrs["Cavity_OpSetFanSpeed"]["EnumValues"] = {"1": "Automatic", "3": "High"}
    attrs["Sys_OpSetQuietModeEnabled"]["DeviceIO"] = "RO"
    del attrs["Sys_DisplaySetBrightness"]["EnumValues"]["4"]

    aiointercept_mock.post(
        backend_selector.device_data_model_url, payload={"SAIDAIRCON1": model}
    )
    assert await unconnected_manager.connect()
    aircon = unconnected_manager.aircons[0]
    assert aircon.get_supported_modes() == {Mode.Cool, Mode.Fan}
    assert aircon.get_supported_fan_speeds() == {FanSpeed.Auto}
    assert aircon.get_supported_controls() == set()


def test_missing_controls_are_unknown(model: dict[str, Any]) -> None:
    common = model["personality"]["capability"][0]["Features"]["Common"]
    common.clear()
    common["PowerOn"] = {"Visible": True}
    profile = parse_aircon_capability_profile(model)
    assert profile is not None
    assert profile.controls is None


def test_reject_incompatible_toggle_payload(model: dict[str, Any]) -> None:
    common = model["personality"]["capability"][0]["Features"]["Common"]
    common["TurboMode"]["Payload"]["Enabled"]["Cavity_OpSetTurboMode"] = "0"
    profile = parse_aircon_capability_profile(model)
    assert profile is not None and profile.controls is not None
    assert Control.TurboMode not in profile.controls
    assert Control.EcoMode in profile.controls


@pytest.mark.parametrize(
    "model",
    [
        {"personality": None},
        {"personality": {"capability": [None, {"Capability": None}]}},
        {"dataModel": {"attributes": [None, {"M2MAttributeName": []}]}},
    ],
)
async def test_unknown_aircon_capabilities(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    model: dict[str, Any],
) -> None:
    aiointercept_mock.post(
        backend_selector.device_data_model_url, payload={"SAIDAIRCON1": model}
    )
    assert await unconnected_manager.connect()
    aircon = unconnected_manager.aircons[0]
    assert aircon.get_supported_modes() is None
    assert aircon.get_supported_fan_speeds() is None
    assert aircon.get_supported_controls() is None
    assert aircon.get_current_temp() == 23
