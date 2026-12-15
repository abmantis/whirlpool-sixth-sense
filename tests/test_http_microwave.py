import json
import logging
from collections.abc import Callable

import pytest
from aiointercept import aiointercept
from yarl import URL

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.auth import Auth
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.microwave import Microwave, MicrowaveProgram
from whirlpool.microwave import (
    HoodFanSpeed,
    MicrowaveCavityState,
    MicrowaveDoorStatus,
    Recipe,
)

from . import DATA_DIR


def _microwave(appliances_manager: AppliancesManager) -> Microwave:
    mwo = next(m for m in appliances_manager.microwaves if m.said == "SAIDMWO1")
    assert isinstance(mwo, Microwave)
    return mwo


async def test_mwo_data_model_is_a_microwave_not_an_oven(
    appliances_manager: AppliancesManager,
):
    assert "SAIDMWO1" in [m.said for m in appliances_manager.microwaves]
    assert "SAIDMWO1" not in [o.said for o in appliances_manager.ovens]


async def test_attributes(appliances_manager: AppliancesManager):
    mwo = _microwave(appliances_manager)
    assert mwo.get_online() is True
    assert mwo.get_cavity_state() == MicrowaveCavityState.Cooking
    assert mwo.get_door_status() == MicrowaveDoorStatus.Closed
    assert mwo.get_door_locked() is None
    assert mwo.get_cavity_light() is True
    # microwave-only cycle: the W9 reports a display temperature of 0
    assert mwo.get_display_temperature() is None
    assert mwo.get_display_temperature_unit() == "C"
    assert mwo.get_turntable_enabled() is True
    assert mwo.get_mwo_power_level() is None
    assert mwo.get_cook_power_watts() == 900
    assert mwo.get_cook_timer_state() == "running"
    assert mwo.get_cook_timer_total_seconds() == 30
    assert mwo.get_cook_time_remaining() == 17
    assert mwo.get_cook_time_elapsed() == 14
    assert mwo.get_cycle_count() == 32
    assert mwo.get_control_locked() is False
    assert mwo.get_sabbath_mode() is False
    assert mwo.get_kitchen_timer().get_remaining_time() == 0
    assert mwo.get_active_recipe_id() is None
    assert mwo.get_hood_fan_speed() is None
    assert mwo.supports_control_lock() is True
    assert mwo.supports_sabbath_mode() is True
    assert mwo.supports_hood_fan() is False
    assert mwo.supports_hood_light_level() is False
    assert mwo.supports_hood_light_color() is False
    assert mwo.supports_quiet_mode() is False


@pytest.mark.parametrize(
    ["method", "arguments", "expected_json"],
    [
        (Microwave.set_cavity_light, {"on": False}, {"Mwo_DisplaySetLightOn": "0"}),
        (Microwave.stop_cook, {}, {"Mwo_OperationSetOperations": "1"}),
        (
            Microwave.set_control_locked,
            {"on": True},
            {"Sys_OperationSetControlLock": "1"},
        ),
        (
            Microwave.set_sabbath_mode,
            {"on": True},
            {"Sys_OperationSetSabbathModeEnabled": "1"},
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
    mwo = _microwave(appliances_manager)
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


async def test_unsupported_setters_send_nothing(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    mwo = _microwave(appliances_manager)
    assert await mwo.set_cook(Recipe.Microwave, 60, power_level=50) is False
    assert await mwo.set_hood_fan_speed(HoodFanSpeed.Low) is False
    assert await mwo.set_quiet_mode(True) is False
    url = backend_selector.appliance_command_url
    assert ("POST", URL(url)) not in aiointercept_mock.requests


@pytest.mark.parametrize(
    ["state_raw", "expected"],
    [
        ("0", MicrowaveCavityState.Idle),
        ("1", MicrowaveCavityState.Cooking),
        ("2", MicrowaveCavityState.Idle),
        ("4", MicrowaveCavityState.Cooking),
        ("8", MicrowaveCavityState.Paused),
        ("13", MicrowaveCavityState.Completed),
        ("9", None),
    ],
)
async def test_cavity_state_values(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    caplog: pytest.LogCaptureFixture,
    state_raw: str,
    expected: MicrowaveCavityState | None,
):
    mwo = _microwave(appliances_manager)
    with open(DATA_DIR / "mock_data.json") as f:
        payload = json.load(f)[mwo.said]
    payload["attributes"]["Mwo_OperationStatusState"]["value"] = state_raw

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    caplog.set_level(logging.ERROR)
    caplog.clear()
    assert mwo.get_cavity_state() == expected
    assert not caplog.records


@pytest.mark.parametrize(
    ["cook_timer_raw", "expected"],
    [
        ("0", MicrowaveCavityState.Idle),
        ("1", MicrowaveCavityState.Paused),
        ("2", MicrowaveCavityState.Paused),
        ("3", MicrowaveCavityState.Idle),
    ],
)
async def test_door_open_state_uses_cook_timer(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    cook_timer_raw: str,
    expected: MicrowaveCavityState,
):
    """State 7 means the door is open; only a cycle in progress is paused."""
    mwo = _microwave(appliances_manager)
    with open(DATA_DIR / "mock_data.json") as f:
        payload = json.load(f)[mwo.said]
    payload["attributes"]["Mwo_OperationStatusState"]["value"] = "7"
    payload["attributes"]["Mwo_OperationStatusCookTimeState"]["value"] = cook_timer_raw

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()
    assert mwo.get_cavity_state() == expected


@pytest.mark.parametrize(
    ["snapshot", "cavity", "door", "timer", "remaining", "watts", "light", "cycles"],
    [
        (
            "IDLE",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Closed,
            "idle",
            0,
            0,
            False,
            33,
        ),
        (
            "DOOR_OPEN",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Open,
            "idle",
            0,
            0,
            True,
            33,
        ),
        (
            "RUNNING",
            MicrowaveCavityState.Cooking,
            MicrowaveDoorStatus.Closed,
            "running",
            17,
            900,
            True,
            32,
        ),
        (
            "PAUSED",
            MicrowaveCavityState.Paused,
            MicrowaveDoorStatus.Open,
            "paused",
            12,
            900,
            True,
            32,
        ),
        (
            "PAUSED_DOOR_CLOSED",
            MicrowaveCavityState.Paused,
            MicrowaveDoorStatus.Closed,
            "paused",
            12,
            900,
            True,
            32,
        ),
        (
            "COMPLETED",
            MicrowaveCavityState.Completed,
            MicrowaveDoorStatus.Closed,
            "completed",
            2,
            900,
            True,
            32,
        ),
    ],
)
async def test_real_appliance_snapshots(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    snapshot: str,
    cavity: MicrowaveCavityState,
    door: MicrowaveDoorStatus,
    timer: str,
    remaining: int,
    watts: int,
    light: bool,
    cycles: int,
):
    """W9 MWO snapshots (identifiers redacted).

    Based on a real appliance, but some snapshots might be generated.
    """
    mwo = _microwave(appliances_manager)
    with open(
        DATA_DIR / "microwave_ddm_cooking_bi_mwo_self_clean_steam_tourmaline_v2.json"
    ) as f:
        payload = json.load(f)[snapshot]

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_online() is True
    assert mwo.get_cavity_state() == cavity
    assert mwo.get_door_status() == door
    assert mwo.get_cook_timer_state() == timer
    assert mwo.get_cook_time_remaining() == remaining
    assert mwo.get_cook_power_watts() == watts
    assert mwo.get_cavity_light() is light
    assert mwo.get_display_temperature_unit() == "C"
    assert mwo.get_cycle_count() == cycles


@pytest.mark.parametrize(
    ["snapshot", "cavity", "door", "timer", "display_temp"],
    [
        ("IDLE", MicrowaveCavityState.Idle, MicrowaveDoorStatus.Closed, "idle", None),
        (
            "DOOR_OPEN",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Open,
            "idle",
            None,
        ),
        (
            "WAITING",
            MicrowaveCavityState.Paused,
            MicrowaveDoorStatus.Closed,
            "running",
            91.0,
        ),
        (
            "COOKING",
            MicrowaveCavityState.Cooking,
            MicrowaveDoorStatus.Closed,
            "running",
            105.0,
        ),
        (
            "COMPLETED",
            MicrowaveCavityState.Completed,
            MicrowaveDoorStatus.Closed,
            "completed",
            105.0,
        ),
        (
            "EXTENDED",
            MicrowaveCavityState.Cooking,
            MicrowaveDoorStatus.Closed,
            "running",
            105.0,
        ),
        (
            "INTERRUPTED",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Closed,
            "idle",
            None,
        ),
    ],
)
async def test_w11i_mw161_snapshots(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    snapshot: str,
    cavity: MicrowaveCavityState,
    door: MicrowaveDoorStatus,
    timer: str,
    display_temp: float | None,
):
    """W11I MW161 snapshots from #191 (data model ..._MWO_..._INDIGO_V2).

    Based on a real appliance, but some snapshots might be generated.
    """
    mwo = _microwave(appliances_manager)
    with open(
        DATA_DIR / "microwave_ddm_cooking_bi_mwo_self_clean_steam_indigo_v2.json"
    ) as f:
        payload = json.load(f)[snapshot]

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_cavity_state() == cavity
    assert mwo.get_door_status() == door
    assert mwo.get_cook_timer_state() == timer
    assert mwo.get_display_temperature() == display_temp
    assert mwo.get_display_temperature_unit() == "C"


def _add_midi_microwave(
    appliances_manager: AppliancesManager, data_model: str
) -> Microwave:
    http_manager = appliances_manager._http_appliances_manager
    http_manager._add_appliance(
        {
            "SAID": "SAIDMIDI1",
            "APPLIANCE_NAME": "Microwave",
            "CATEGORY_NAME": "Cooking",
            "MODEL_NO": "859991569230",
            "SERIAL": "000000000000",
            "DATA_MODEL_KEY": data_model,
        }
    )
    mwo = next(m for m in http_manager.microwaves if m.said == "SAIDMIDI1")
    assert isinstance(mwo, Microwave)
    return mwo


@pytest.mark.parametrize(
    "data_model",
    [
        "DDM_COOKING_BI_MIDI_STEAM_TOURMALINE_V1",
        "DDM_COOKING_BI_MIDI_STEAM_TOURMALINE_V2",
    ],
)
async def test_midi_steam_data_model_is_a_microwave(
    appliances_manager: AppliancesManager, data_model: str
):
    # These built-in microwaves report Mwo_* attributes even though their data
    # model has no "_mwo_" in it.
    _add_midi_microwave(appliances_manager, data_model)
    http_manager = appliances_manager._http_appliances_manager

    assert "SAIDMIDI1" not in [o.said for o in http_manager.ovens]
    assert "SAIDMIDI1" not in [a.said for a in http_manager.unsupported_appliances]


async def test_midi_steam_tourmaline_v2_snapshot(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    """Real W9 built-in microwave snapshot (identifiers redacted)."""
    mwo = _add_midi_microwave(
        appliances_manager, "DDM_COOKING_BI_MIDI_STEAM_TOURMALINE_V2"
    )
    with open(DATA_DIR / "microwave_ddm_cooking_bi_midi_steam_tourmaline_v2.json") as f:
        payload = json.load(f)["IDLE"]

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_online() is True
    assert mwo.get_cavity_state() == MicrowaveCavityState.Idle
    assert mwo.get_door_status() == MicrowaveDoorStatus.Closed
    assert mwo.get_cook_timer_state() == "idle"
    assert mwo.get_cook_time_remaining() == 0
    assert mwo.get_cavity_light() is False
    assert mwo.get_turntable_enabled() is True
    assert mwo.get_display_temperature_unit() == "C"
    assert mwo.get_cycle_count() == 1


def _command_payload(said: str, body: dict) -> dict:
    return {"body": body, "header": {"said": said, "command": "setAttributes"}}


# Payloads match what the official app makes the appliance report for each
# manual program (DDM_COOKING_BI_MIDI_STEAM_TOURMALINE_V2)
@pytest.mark.parametrize(
    ["arguments", "expected_json"],
    [
        (
            {
                "program": MicrowaveProgram.Microwave,
                "duration_seconds": 60,
                "power_watts": 1000,
            },
            {
                "Mwo_ModeSetCook": "1",
                "Mwo_CycleSetCookPowerWatts": "1000",
                "Mwo_TimeSetCookTimeSet": "60",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {"program": MicrowaveProgram.Crisp, "duration_seconds": 60},
            {
                "Mwo_ModeSetBrowningPan": "1",
                "Mwo_TimeSetCookTimeSet": "60",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {
                "program": MicrowaveProgram.ConvectBake,
                "target_temp": 160,
                "preheat": True,
            },
            {
                "Mwo_ModeSetRegularConvectBake": "1",
                "Mwo_CycleSetTargetTemp": "1600",
                "Mwo_CycleSetPreheatOn": "1",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {
                "program": MicrowaveProgram.ConvectBakeMicrowave,
                "duration_seconds": 60,
                "power_watts": 160,
                "target_temp": 160,
            },
            {
                "Mwo_ModeSetRegularConvectBakeAndMw": "1",
                "Mwo_CycleSetCookPowerWatts": "160",
                "Mwo_CycleSetTargetTemp": "1600",
                "Mwo_TimeSetCookTimeSet": "60",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {"program": MicrowaveProgram.Grill, "delay_seconds": 60},
            {
                "Mwo_ModeSetBroilAndGrill": "1",
                "Mwo_CycleSetBroilLevel": "5",
                "Mwo_TimeSetDelayTime": "60",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {
                "program": MicrowaveProgram.GrillMicrowave,
                "duration_seconds": 60,
                "power_watts": 350,
            },
            {
                "Mwo_ModeSetBroilAndGrill": "4",
                "Mwo_CycleSetCookPowerWatts": "350",
                "Mwo_CycleSetBroilLevel": "5",
                "Mwo_TimeSetCookTimeSet": "60",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {"program": MicrowaveProgram.TurboGrill},
            {
                "Mwo_ModeSetBroilAndGrill": "5",
                "Mwo_CycleSetBroilLevel": "5",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {
                "program": MicrowaveProgram.TurboGrillMicrowave,
                "duration_seconds": 60,
                "power_watts": 650,
            },
            {
                "Mwo_ModeSetBroilAndGrill": "6",
                "Mwo_CycleSetCookPowerWatts": "650",
                "Mwo_CycleSetBroilLevel": "5",
                "Mwo_TimeSetCookTimeSet": "60",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {"program": MicrowaveProgram.RapidPreheat, "target_temp": 160},
            {
                "Mwo_ModeSetConvectBake": "20",
                "Mwo_CycleSetTargetTemp": "1600",
                "Mwo_CycleSetPreheatOn": "1",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {"program": MicrowaveProgram.KeepWarm, "duration_seconds": 600},
            {
                "Mwo_ModeSetKeepWarm": "1",
                "Mwo_CycleSetTargetTemp": "650",
                "Mwo_TimeSetCookTimeSet": "600",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            {"program": MicrowaveProgram.BreadProof},
            {
                "Mwo_CycleSetBreadProof": "1",
                "Mwo_CycleSetTargetTemp": "400",
                "Mwo_OperationSetOperations": "2",
            },
        ),
    ],
)
async def test_start_program(
    appliances_manager: AppliancesManager,
    auth: Auth,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    arguments: dict,
    expected_json: dict,
):
    mwo = _microwave(appliances_manager)
    url = backend_selector.appliance_command_url
    payload = _command_payload(mwo.said, expected_json)

    aiointercept_mock.post(url, payload={"json": payload})
    assert await mwo.start_program(**arguments)

    aiointercept_mock.assert_called_with(
        url=url,
        method="POST",
        data=None,
        json=payload,
        headers=auth.create_headers(),
    )
    request_kwargs = aiointercept_mock.requests[("POST", URL(url))][0].kwargs
    assert request_kwargs is not None
    sent_json = request_kwargs["json"]
    assert sent_json is not None
    sent = sent_json["body"]
    # The start operation must come after the values it applies
    assert list(sent)[-1] == "Mwo_OperationSetOperations"


@pytest.mark.parametrize(
    "arguments",
    [
        # power missing, not in the program's list, or for a program without it
        {"program": MicrowaveProgram.Microwave, "duration_seconds": 60},
        {
            "program": MicrowaveProgram.Microwave,
            "duration_seconds": 60,
            "power_watts": 700,
        },
        {
            "program": MicrowaveProgram.ConvectBakeMicrowave,
            "duration_seconds": 60,
            "power_watts": 500,
            "target_temp": 160,
        },
        {"program": MicrowaveProgram.Grill, "power_watts": 350},
        # temperature missing, out of range, not a multiple of 5 or not taken
        {"program": MicrowaveProgram.ConvectBake},
        {"program": MicrowaveProgram.ConvectBake, "target_temp": 230},
        {"program": MicrowaveProgram.ConvectBake, "target_temp": 162},
        {"program": MicrowaveProgram.KeepWarm, "target_temp": 70},
        # preheat on a program that does not offer it
        {"program": MicrowaveProgram.Grill, "preheat": True},
        # microwave programs need a cook time, rapid preheat takes none
        {"program": MicrowaveProgram.Microwave, "power_watts": 1000},
        {"program": MicrowaveProgram.Crisp},
        {
            "program": MicrowaveProgram.RapidPreheat,
            "target_temp": 160,
            "duration_seconds": 60,
        },
        {"program": MicrowaveProgram.Grill, "duration_seconds": -1},
        # delay only on the grill programs that offer it
        {
            "program": MicrowaveProgram.Microwave,
            "duration_seconds": 60,
            "power_watts": 1000,
            "delay_seconds": 60,
        },
        {"program": MicrowaveProgram.Grill, "delay_seconds": -1},
    ],
)
async def test_start_program_rejects_invalid_parameters(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    arguments: dict,
):
    mwo = _microwave(appliances_manager)
    with pytest.raises(ValueError):
        await mwo.start_program(**arguments)
    url = backend_selector.appliance_command_url
    assert ("POST", URL(url)) not in aiointercept_mock.requests


@pytest.mark.parametrize(
    ["state_raw", "preheating", "preheat_reached", "delayed_start"],
    [
        ("0", False, False, False),
        ("1", True, False, False),
        ("4", False, False, False),
        ("8", False, True, False),
        ("12", False, False, True),
    ],
)
async def test_program_state_getters(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    state_raw: str,
    preheating: bool,
    preheat_reached: bool,
    delayed_start: bool,
):
    mwo = _microwave(appliances_manager)
    with open(DATA_DIR / "mock_data.json") as f:
        payload = json.load(f)[mwo.said]
    payload["attributes"]["Mwo_OperationStatusState"]["value"] = state_raw
    payload["attributes"]["Mwo_TimeStatusDelayTimeRemaining"] = {
        "value": "54",
        "updateTime": 1,
    }

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_preheating() is preheating
    assert mwo.get_preheat_reached() is preheat_reached
    assert mwo.get_delayed_start() is delayed_start
    assert mwo.get_delay_time_remaining() == 54


@pytest.mark.parametrize(
    ["reply", "accepted"],
    [
        (
            {
                "transaction_id": "1",
                "message": "Command executed successfully",
                "status": "00",
            },
            True,
        ),
        (
            {
                "transaction_id": "2",
                "message": "Negative acknowlegment received",
                "status": "02",
            },
            False,
        ),
        ({}, True),
    ],
)
async def test_send_attributes_reports_refused_commands(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    reply: dict,
    accepted: bool,
):
    mwo = _microwave(appliances_manager)
    aiointercept_mock.post(backend_selector.appliance_command_url, payload=reply)
    assert await mwo.send_attributes({"Mwo_OperationSetOperations": "1"}) is accepted
    assert mwo.last_command_reply == reply
