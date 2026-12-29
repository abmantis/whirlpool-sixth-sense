import json
import logging
from collections.abc import Callable

import pytest
from aiointercept import aiointercept
from yarl import URL

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.auth import Auth
from whirlpool.backendselector import BackendSelector
from whirlpool.oven import (
    Cavity,
    CavityState,
    CleanOvenMode,
    CookMode,
    CookOperation,
    KitchenTimerState,
    Oven,
)

from . import DATA_DIR


async def test_attributes(appliances_manager: AppliancesManager):
    oven1 = appliances_manager.ovens[0]
    assert oven1.get_online() is True
    assert oven1.get_door_opened() is False
    assert oven1.get_control_locked() is False
    assert oven1.get_sabbath_mode() is False
    assert oven1.get_display_brightness_percent() == 90
    assert oven1.get_oven_cavity_exists(Cavity.Upper) is True
    assert oven1.get_oven_cavity_exists(Cavity.Lower) is False
    assert oven1.get_light(Cavity.Upper) is False
    assert oven1.get_meat_probe_status(Cavity.Upper) is False
    assert oven1.get_cook_time(Cavity.Upper) == 81
    assert oven1.get_temp(Cavity.Upper) == 37.7
    assert oven1.get_target_temp(Cavity.Upper) == 176.6
    assert oven1.get_cavity_state(Cavity.Upper) == CavityState.Preheating
    assert oven1.get_cook_mode(Cavity.Upper) == CookMode.Bake
    assert oven1.get_door_locked(Cavity.Upper) is False
    assert oven1.get_clean_oven_status(Cavity.Upper) is False
    assert oven1.get_clean_oven_mode(Cavity.Upper) == CleanOvenMode.Idle
    assert oven1.get_cook_time_remaining(Cavity.Upper) == 1200
    assert oven1.get_preheat_time_remaining(Cavity.Upper) == 300
    assert oven1.get_preheat(Cavity.Upper) is False
    timer1 = oven1.get_kitchen_timer()
    assert timer1.get_total_time() == 300
    assert timer1.get_remaining_time() == 180
    assert timer1.get_state() == KitchenTimerState.Running

    oven2 = appliances_manager.ovens[1]
    assert oven2.get_online() is True
    assert oven2.get_door_opened() is True
    assert oven2.get_control_locked() is True
    assert oven2.get_sabbath_mode() is False
    assert oven2.get_display_brightness_percent() == 70
    assert oven2.get_oven_cavity_exists(Cavity.Upper) is True
    assert oven2.get_oven_cavity_exists(Cavity.Lower) is False
    assert oven2.get_light(Cavity.Upper) is False
    assert oven2.get_meat_probe_status(Cavity.Upper) is False
    assert oven2.get_cook_time(Cavity.Upper) == 0
    assert oven2.get_temp(Cavity.Upper) is None
    assert oven2.get_target_temp(Cavity.Upper) is None
    assert oven2.get_cavity_state(Cavity.Upper) == CavityState.Standby
    assert oven2.get_cook_mode(Cavity.Upper) == CookMode.Standby
    timer2 = oven2.get_kitchen_timer()
    assert timer2.get_total_time() == 0
    assert timer2.get_remaining_time() == 0
    assert timer2.get_state() == KitchenTimerState.Standby

    oven3 = appliances_manager.ovens[2]
    assert oven3.get_online() is True
    assert oven3.get_door_opened() is False
    assert oven3.get_control_locked() is False
    assert oven3.get_sabbath_mode() is False
    assert oven3.get_display_brightness_percent() == 90
    assert oven3.get_oven_cavity_exists(Cavity.Upper) is True
    assert oven3.get_oven_cavity_exists(Cavity.Lower) is False
    assert oven3.get_light(Cavity.Upper) is False
    assert oven3.get_meat_probe_status(Cavity.Upper) is False
    assert oven3.get_cook_time(Cavity.Upper) == 0
    assert oven3.get_temp(Cavity.Upper) is None
    assert oven3.get_target_temp(Cavity.Upper) is None
    assert oven3.get_cavity_state(Cavity.Upper) == CavityState.Standby
    assert oven3.get_cook_mode(Cavity.Upper) == CookMode.Standby
    assert oven3.get_door_locked(Cavity.Upper) is True
    assert oven3.get_clean_oven_status(Cavity.Upper) is True
    assert oven3.get_clean_oven_mode(Cavity.Upper) == CleanOvenMode.Are
    assert oven3.get_cook_time_remaining(Cavity.Upper) == 0
    assert oven3.get_preheat_time_remaining(Cavity.Upper) == 0


@pytest.mark.parametrize(
    ["raw_state", "expected_state"],
    [
        ("0", CavityState.Standby),
        ("1", CavityState.Preheating),
        ("2", CavityState.Cooking),
        ("3", CavityState.Programming),
        ("4", CavityState.Delaying),
        ("10", CavityState.PostCycleProgramming),
    ],
)
async def test_cavity_state_values(
    appliances_manager: AppliancesManager,
    raw_state: str,
    expected_state: CavityState,
) -> None:
    oven = appliances_manager._http_appliances_manager.ovens[0]
    oven.update_attributes({"OvenUpperCavity_OpStatusState": raw_state}, 0)
    assert oven.get_cavity_state(Cavity.Upper) == expected_state


@pytest.mark.parametrize(
    ["raw_mode", "expected_mode"],
    [(str(mode.value), mode) for mode in CookMode],
)
async def test_cook_mode_values(
    appliances_manager: AppliancesManager, raw_mode: str, expected_mode: CookMode
):
    oven = appliances_manager._http_appliances_manager.ovens[0]
    oven.update_attributes({"OvenUpperCavity_CycleSetCommonMode": raw_mode}, 0)
    assert oven.get_cook_mode(Cavity.Upper) == expected_mode


@pytest.mark.parametrize(
    ["method", "arguments", "expected_json"],
    [
        (Oven.set_control_locked, {"on": True}, {"Sys_OperationSetControlLock": "1"}),
        (Oven.set_control_locked, {"on": False}, {"Sys_OperationSetControlLock": "0"}),
        (Oven.set_light, {"on": True}, {"OvenUpperCavity_DisplaySetLightOn": "1"}),
        (
            Oven.set_cook,
            {"mode": CookMode.Bake, "cavity": Cavity.Upper, "target_temp": 260},
            {
                "OvenUpperCavity_CycleSetCommonMode": "2",
                "OvenUpperCavity_CycleSetTargetTemp": "2600",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.Bake, "target_temp": 180, "preheat": True},
            {
                "OvenUpperCavity_CycleSetCommonMode": "2",
                "OvenUpperCavity_CycleSetTargetTemp": "1800",
                "OvenUpperCavity_CycleSetPreheatOn": "1",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {
                "mode": CookMode.Bake,
                "target_temp": 200,
                "operation_type": CookOperation.Modify,
                "preheat": False,
            },
            {
                "OvenUpperCavity_CycleSetCommonMode": "2",
                "OvenUpperCavity_CycleSetTargetTemp": "2000",
                "OvenUpperCavity_CycleSetPreheatOn": "0",
                "OvenUpperCavity_OpSetOperations": "4",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.Broil, "cavity": Cavity.Upper, "target_temp": 260},
            {
                "OvenUpperCavity_CycleSetCommonMode": "8",
                "OvenUpperCavity_CycleSetTargetTemp": "2600",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.ConvectBroil, "cavity": Cavity.Upper, "target_temp": 260},
            {
                "OvenUpperCavity_CycleSetCommonMode": "9",
                "OvenUpperCavity_CycleSetTargetTemp": "2600",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.ConvectBake, "cavity": Cavity.Upper, "target_temp": 260},
            {
                "OvenUpperCavity_CycleSetCommonMode": "6",
                "OvenUpperCavity_CycleSetTargetTemp": "2600",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.KeepWarm, "cavity": Cavity.Upper, "target_temp": 100},
            {
                "OvenUpperCavity_CycleSetCommonMode": "24",
                "OvenUpperCavity_CycleSetTargetTemp": "1000",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.AirFry, "cavity": Cavity.Upper, "target_temp": 260},
            {
                "OvenUpperCavity_CycleSetCommonMode": "41",
                "OvenUpperCavity_CycleSetTargetTemp": "2600",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.ConvectRoast, "cavity": Cavity.Upper, "target_temp": 260},
            {
                "OvenUpperCavity_CycleSetCommonMode": "16",
                "OvenUpperCavity_CycleSetTargetTemp": "2600",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.FastPreheat, "cavity": Cavity.Upper, "target_temp": 180},
            {
                "OvenUpperCavity_CycleSetCommonMode": "1",
                "OvenUpperCavity_CycleSetTargetTemp": "1800",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.TrueConvect, "cavity": Cavity.Upper, "target_temp": 180},
            {
                "OvenUpperCavity_CycleSetCommonMode": "14",
                "OvenUpperCavity_CycleSetTargetTemp": "1800",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {
                "mode": CookMode.ConvenienceFood,
                "cavity": Cavity.Upper,
                "target_temp": 180,
            },
            {
                "OvenUpperCavity_CycleSetCommonMode": "20",
                "OvenUpperCavity_CycleSetTargetTemp": "1800",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.BreadProof, "cavity": Cavity.Upper, "target_temp": 180},
            {
                "OvenUpperCavity_CycleSetCommonMode": "23",
                "OvenUpperCavity_CycleSetTargetTemp": "1800",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.EcoForcedAir, "cavity": Cavity.Upper, "target_temp": 180},
            {
                "OvenUpperCavity_CycleSetCommonMode": "25",
                "OvenUpperCavity_CycleSetTargetTemp": "1800",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.set_cook,
            {"mode": CookMode.Defrost, "cavity": Cavity.Upper, "target_temp": 180},
            {
                "OvenUpperCavity_CycleSetCommonMode": "26",
                "OvenUpperCavity_CycleSetTargetTemp": "1800",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            Oven.stop_cook,
            {"cavity": Cavity.Upper},
            {"OvenUpperCavity_OpSetOperations": "1"},
        ),
        (
            Oven.set_sabbath_mode,
            {"on": True},
            {"Sys_OperationSetSabbathModeEnabled": "1"},
        ),
        (
            Oven.set_display_brightness_percent,
            {"pct": 50},
            {"Sys_DisplaySetBrightnessPercent": "50"},
        ),
    ],
)
async def test_setters(
    appliances_manager: AppliancesManager,
    auth: Auth,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    method: Callable,
    arguments: dict,
    expected_json: dict,
):
    oven = appliances_manager.ovens[0]
    expected_payload = {
        "json": {
            "body": expected_json,
            "header": {"said": oven.said, "command": "setAttributes"},
        }
    }

    post_request_call_kwargs = {
        "url": backend_selector.appliance_command_url,
        "method": "POST",
        "data": None,
        "json": expected_payload["json"],
        "headers": auth.create_headers(),
    }

    url = backend_selector.appliance_command_url

    # add call, call method
    aiointercept_mock.post(url, payload=expected_payload)
    assert await getattr(oven, method.__name__)(**arguments)

    # assert args and length
    aiointercept_mock.assert_called_with(**post_request_call_kwargs)
    assert len(aiointercept_mock.requests[("POST", URL(url))]) == 1


async def test_set_cook_sends_preheat_before_operation(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    # The oven ignores the preheat setting when it comes after the operation
    oven = appliances_manager.ovens[0]
    url = backend_selector.appliance_command_url
    aiointercept_mock.post(url, payload={})
    assert await oven.set_cook(target_temp=180, mode=CookMode.Bake, preheat=True)

    call = aiointercept_mock.requests[("POST", URL(url))][0]
    body = (await call.json())["body"]
    assert list(body)[-2:] == [
        "OvenUpperCavity_CycleSetPreheatOn",
        "OvenUpperCavity_OpSetOperations",
    ]


async def test_cavity_state_missing_attribute_no_error(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    caplog: pytest.LogCaptureFixture,
):
    """A missing cavity-state attribute (oven off / not reporting) must not
    log an error — it's a normal "no state" case, not an unknown value."""
    oven = appliances_manager.ovens[0]
    with open(DATA_DIR / "mock_data.json") as f:
        payload = json.load(f)[oven.said]
    del payload["attributes"]["OvenUpperCavity_OpStatusState"]

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(oven.said), payload=payload
    )
    assert await oven.fetch_data()

    caplog.set_level(logging.ERROR)
    caplog.clear()
    assert oven.get_cavity_state(Cavity.Upper) is None
    assert not caplog.records
