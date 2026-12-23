"""Over-the-range microwave with a hood on the HTTP API (DDM_COOKING_MHC76_V1, #243).

The fixtures come from a real Whirlpool WMH78019HZ05. Only the two hood attributes
changed between captures of the hood states set on the appliance panel, so the
tests set those on top of the hood-off capture.
"""

import json
import logging
from collections.abc import Callable
from typing import Any

import pytest
from aiointercept import aiointercept
from yarl import URL

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.auth import Auth
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.capabilities import parse_microwave_capability_profile
from whirlpool.httpapi.microwave import Microwave
from whirlpool.microwave import (
    HoodFanSpeed,
    HoodLightColor,
    HoodLightLevel,
    MicrowaveCavityState,
    MicrowaveDoorStatus,
)
from whirlpool.types import CommandStatus

from . import DATA_DIR

# Its model name is not one the library knows, so only the data model can
# identify it as a microwave
SAID = "SAIDUNSUPPORTED1"


def _data_model() -> dict[str, Any]:
    with open(DATA_DIR / "capability_DDM_COOKING_MHC76_V1.json") as f:
        return json.load(f)


@pytest.fixture
async def manager(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> AppliancesManager:
    aiointercept_mock.post(
        backend_selector.device_data_model_url, payload={SAID: _data_model()}
    )
    assert await unconnected_manager.connect()
    await _load_hood_state(
        _microwave(unconnected_manager), backend_selector, aiointercept_mock, "0", "0"
    )
    return unconnected_manager


def _microwave(manager: AppliancesManager, said: str = SAID) -> Microwave:
    mwo = next(m for m in manager.microwaves if m.said == said)
    assert isinstance(mwo, Microwave)
    return mwo


async def _load_hood_state(
    mwo: Microwave,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    fan_raw: str,
    light_raw: str,
) -> None:
    with open(DATA_DIR / "data_microwave_WMH78019HZ05-b24678df.json") as f:
        payload = json.load(f)
    payload["attributes"]["Hood_OperationSetExhaustFanSpeed"]["value"] = fan_raw
    payload["attributes"]["Hood_OperationSetSurfaceLight"]["value"] = light_raw
    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()


async def test_identified_as_microwave_from_data_model(
    manager: AppliancesManager,
):
    assert SAID in [m.said for m in manager.microwaves]
    assert SAID not in [o.said for o in manager.ovens]
    assert not manager.unsupported_appliances


async def test_attributes(manager: AppliancesManager):
    mwo = _microwave(manager)
    assert mwo.get_online() is True
    assert mwo.get_cavity_state() == MicrowaveCavityState.Idle
    assert mwo.get_door_status() == MicrowaveDoorStatus.Closed
    assert mwo.get_cavity_light() is False
    assert mwo.get_cook_timer_state() == "idle"
    assert mwo.get_hood_fan_speed() == HoodFanSpeed.Off
    assert mwo.get_hood_light_level() == HoodLightLevel.Off
    assert mwo.get_hood_light_color() is None
    assert mwo.supports_hood_fan() is True
    assert mwo.supports_hood_light_level() is True
    assert mwo.get_hood_fan_speeds() == {
        HoodFanSpeed.Off,
        HoodFanSpeed.Low,
        HoodFanSpeed.Medium,
        HoodFanSpeed.High,
        HoodFanSpeed.Boost,
    }
    assert mwo.get_hood_light_levels() == {
        HoodLightLevel.Off,
        HoodLightLevel.Low,
        HoodLightLevel.High,
    }
    assert mwo.supports_hood_light_color() is False


async def test_builtin_microwave_has_no_hood(manager: AppliancesManager):
    w9 = _microwave(manager, "SAIDMWO1")
    assert w9.get_hood_fan_speed() is None
    assert w9.get_hood_light_level() is None
    assert w9.supports_hood_fan() is False
    assert w9.supports_hood_light_level() is False
    assert w9.get_hood_fan_speeds() == set()
    assert w9.get_hood_light_levels() == set()


@pytest.mark.parametrize(
    ["fan_raw", "light_raw", "fan", "light"],
    [
        ("0", "0", HoodFanSpeed.Off, HoodLightLevel.Off),
        ("2", "2", HoodFanSpeed.Low, HoodLightLevel.Low),
        ("4", "0", HoodFanSpeed.Medium, HoodLightLevel.Off),
        # The panel's medium-high and high speeds
        ("5", "0", HoodFanSpeed.High, HoodLightLevel.Off),
        ("6", "0", HoodFanSpeed.Boost, HoodLightLevel.Off),
        ("4", "4", HoodFanSpeed.Medium, HoodLightLevel.High),
    ],
)
async def test_hood_states(
    manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    fan_raw: str,
    light_raw: str,
    fan: HoodFanSpeed,
    light: HoodLightLevel,
):
    mwo = _microwave(manager)
    await _load_hood_state(mwo, backend_selector, aiointercept_mock, fan_raw, light_raw)

    assert mwo.get_hood_fan_speed() == fan
    assert mwo.get_hood_light_level() == light
    assert mwo.get_cavity_state() == MicrowaveCavityState.Idle
    assert mwo.get_door_status() == MicrowaveDoorStatus.Closed


@pytest.mark.parametrize(
    ["method", "arguments", "expected_json"],
    [
        (
            Microwave.set_hood_fan_speed,
            {"speed": HoodFanSpeed.Off},
            {"Hood_OperationSetExhaustFanSpeed": "0"},
        ),
        (
            Microwave.set_hood_fan_speed,
            {"speed": HoodFanSpeed.Low},
            {"Hood_OperationSetExhaustFanSpeed": "2"},
        ),
        (
            Microwave.set_hood_fan_speed,
            {"speed": HoodFanSpeed.Medium},
            {"Hood_OperationSetExhaustFanSpeed": "4"},
        ),
        (
            Microwave.set_hood_fan_speed,
            {"speed": HoodFanSpeed.High},
            {"Hood_OperationSetExhaustFanSpeed": "5"},
        ),
        (
            Microwave.set_hood_fan_speed,
            {"speed": HoodFanSpeed.Boost},
            {"Hood_OperationSetExhaustFanSpeed": "6"},
        ),
        (
            Microwave.set_hood_light_level,
            {"level": HoodLightLevel.Off},
            {"Hood_OperationSetSurfaceLight": "0"},
        ),
        (
            Microwave.set_hood_light_level,
            {"level": HoodLightLevel.Low},
            {"Hood_OperationSetSurfaceLight": "2"},
        ),
        (
            Microwave.set_hood_light_level,
            {"level": HoodLightLevel.High},
            {"Hood_OperationSetSurfaceLight": "4"},
        ),
    ],
)
async def test_hood_setters(
    manager: AppliancesManager,
    auth: Auth,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    method: Callable,
    arguments: dict,
    expected_json: dict,
):
    mwo = _microwave(manager)
    expected_payload = {
        "json": {
            "body": expected_json,
            "header": {"said": mwo.said, "command": "setAttributes"},
        }
    }
    url = backend_selector.appliance_command_url

    aiointercept_mock.post(url, payload=expected_payload)
    assert await getattr(mwo, method.__name__)(**arguments)

    aiointercept_mock.assert_called_with(
        url=url,
        method="POST",
        data=None,
        json=expected_payload["json"],
        headers=auth.create_headers(),
    )
    assert len(aiointercept_mock.requests[("POST", URL(url))]) == 1


async def test_unsupported_hood_values_send_nothing(
    manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    mwo = _microwave(manager)
    # No medium step on the cooktop light, and no light color on this model
    with pytest.raises(ValueError, match="hood light level 'med' is not supported"):
        await mwo.set_hood_light_level(HoodLightLevel.Medium)
    assert (
        await mwo.set_hood_light_color(HoodLightColor.WarmWhite)
    ).status is CommandStatus.FAILED
    # A built-in microwave has no hood at all
    w9 = _microwave(manager, "SAIDMWO1")
    assert (
        await w9.set_hood_fan_speed(HoodFanSpeed.Low)
    ).status is CommandStatus.FAILED
    assert (
        await w9.set_hood_light_level(HoodLightLevel.Low)
    ).status is CommandStatus.FAILED
    url = backend_selector.appliance_command_url
    assert ("POST", URL(url)) not in aiointercept_mock.requests


async def test_unknown_hood_values(
    manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    caplog: pytest.LogCaptureFixture,
):
    mwo = _microwave(manager)
    await _load_hood_state(mwo, backend_selector, aiointercept_mock, "3", "1")

    with caplog.at_level(logging.DEBUG):
        assert mwo.get_hood_fan_speed() is None
        assert mwo.get_hood_light_level() is None
    assert "Unknown hood fan speed: 3" in caplog.text
    assert "Unknown hood light level: 1" in caplog.text
    # Still a hood, even when the value is unknown
    assert mwo.supports_hood_fan() is True


def test_hood_attributes_without_the_feature_mean_no_hood() -> None:
    """Built-in microwaves can report the hood attributes without having a hood."""
    data_model = _data_model()
    common = data_model["personality"]["capability"][0]["Features"]["Common"]
    common["HoodFan"]["Visible"] = False
    del common["HoodLight"]

    profile = parse_microwave_capability_profile(data_model)
    assert profile.hood_fan_speeds == {}
    assert profile.hood_light_levels == {}


def test_three_speed_hood_keeps_high() -> None:
    data_model = _data_model()
    for attribute in data_model["dataModel"]["attributes"]:
        if attribute["M2MAttributeName"] == "Hood_OperationSetExhaustFanSpeed":
            del attribute["EnumValues"]["5"]

    assert parse_microwave_capability_profile(data_model).hood_fan_speeds == {
        "0": HoodFanSpeed.Off,
        "2": HoodFanSpeed.Low,
        "4": HoodFanSpeed.Medium,
        "6": HoodFanSpeed.High,
    }


@pytest.mark.parametrize(
    "data_model",
    [
        {},
        {"dataModel": None, "personality": None},
        {"personality": {"capability": [{"Features": None}]}},
        {"personality": {"capability": [{"Features": {"Common": None}}]}},
        # The feature without its attribute
        {
            "personality": {
                "capability": [{"Features": {"Common": {"HoodFan": {"Visible": True}}}}]
            }
        },
    ],
)
def test_unknown_data_model_means_no_hood(data_model: dict[str, Any]) -> None:
    profile = parse_microwave_capability_profile(data_model)
    assert profile.hood_fan_speeds == {}
    assert profile.hood_light_levels == {}
