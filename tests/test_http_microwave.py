import json
import logging
from collections.abc import Callable

import pytest
from aiointercept import aiointercept
from yarl import URL

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.auth import Auth
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.microwave import Microwave
from whirlpool.microwave import (
    HoodFanSpeed,
    MicrowaveCavityState,
    MicrowaveCookTimerState,
    MicrowaveDoorStatus,
    Recipe,
)
from whirlpool.types import CommandStatus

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
    assert mwo.get_cook_timer_state() == MicrowaveCookTimerState.Running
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
    assert (
        await mwo.set_cook(Recipe.Microwave, 60, power_level=50)
    ).status is CommandStatus.FAILED
    assert (
        await mwo.set_hood_fan_speed(HoodFanSpeed.Low)
    ).status is CommandStatus.FAILED
    assert (await mwo.set_quiet_mode(True)).status is CommandStatus.FAILED
    url = backend_selector.appliance_command_url
    assert ("POST", URL(url)) not in aiointercept_mock.requests


@pytest.mark.parametrize(
    ["state_raw", "expected"],
    [
        ("0", MicrowaveCavityState.Idle),
        ("1", MicrowaveCavityState.Preheating),
        ("2", MicrowaveCavityState.Idle),
        ("4", MicrowaveCavityState.Cooking),
        ("8", MicrowaveCavityState.PreheatReached),
        ("12", MicrowaveCavityState.DelayedStart),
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
        ("99", None),
        (None, None),
    ],
)
async def test_door_open_state_uses_cook_timer(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    cook_timer_raw: str | None,
    expected: MicrowaveCavityState | None,
):
    """State 7 means the door is open; only a cycle in progress is paused.

    With a missing or unknown cook timer state it can't tell paused from idle.
    """
    mwo = _microwave(appliances_manager)
    with open(DATA_DIR / "mock_data.json") as f:
        payload = json.load(f)[mwo.said]
    payload["attributes"]["Mwo_OperationStatusState"]["value"] = "7"
    if cook_timer_raw is None:
        del payload["attributes"]["Mwo_OperationStatusCookTimeState"]
    else:
        payload["attributes"]["Mwo_OperationStatusCookTimeState"]["value"] = (
            cook_timer_raw
        )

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
            MicrowaveCookTimerState.Idle,
            0,
            0,
            False,
            33,
        ),
        (
            "DOOR_OPEN",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Open,
            MicrowaveCookTimerState.Idle,
            0,
            0,
            True,
            33,
        ),
        (
            "RUNNING",
            MicrowaveCavityState.Cooking,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Running,
            17,
            900,
            True,
            32,
        ),
        (
            "PAUSED",
            MicrowaveCavityState.Paused,
            MicrowaveDoorStatus.Open,
            MicrowaveCookTimerState.Paused,
            12,
            900,
            True,
            32,
        ),
        (
            "PAUSED_DOOR_CLOSED",
            MicrowaveCavityState.Paused,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Paused,
            12,
            900,
            True,
            32,
        ),
        (
            "COMPLETED",
            MicrowaveCavityState.Completed,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Completed,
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
    timer: MicrowaveCookTimerState,
    remaining: int,
    watts: int,
    light: bool,
    cycles: int,
):
    """W9 MWO snapshots (identifiers redacted).

    Based on a real appliance, but some snapshots might be generated.
    """
    mwo = _microwave(appliances_manager)
    with open(DATA_DIR / f"data_microwave_859991542270_{snapshot.lower()}.json") as f:
        payload = json.load(f)

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_online() is True
    assert mwo.get_cavity_state() == cavity
    assert mwo.get_door_status() == door
    # The W11I reports the Hood_* attributes (as "0") but has no hood
    assert mwo.supports_hood_fan() is False
    assert mwo.supports_hood_light_level() is False
    assert mwo.get_hood_fan_speed() is None
    assert mwo.get_hood_light_level() is None
    assert mwo.get_cook_timer_state() == timer
    assert mwo.get_cook_time_remaining() == remaining
    assert mwo.get_cook_power_watts() == watts
    assert mwo.get_cavity_light() is light
    assert mwo.get_display_temperature_unit() == "C"
    assert mwo.get_cycle_count() == cycles


@pytest.mark.parametrize(
    ["snapshot", "cavity", "door", "timer", "display_temp"],
    [
        (
            "IDLE",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Idle,
            None,
        ),
        (
            "DOOR_OPEN",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Open,
            MicrowaveCookTimerState.Idle,
            None,
        ),
        (
            "WAITING",
            MicrowaveCavityState.PreheatReached,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Running,
            91.0,
        ),
        (
            "COOKING",
            MicrowaveCavityState.Cooking,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Running,
            105.0,
        ),
        (
            "COMPLETED",
            MicrowaveCavityState.Completed,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Completed,
            105.0,
        ),
        (
            "EXTENDED",
            MicrowaveCavityState.Cooking,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Running,
            105.0,
        ),
        (
            "INTERRUPTED",
            MicrowaveCavityState.Idle,
            MicrowaveDoorStatus.Closed,
            MicrowaveCookTimerState.Idle,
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
    timer: MicrowaveCookTimerState,
    display_temp: float | None,
):
    """W11I MW161 snapshots from #191 (data model ..._MWO_..._INDIGO_V2).

    Based on a real appliance, but some snapshots might be generated.
    """
    mwo = _microwave(appliances_manager)
    with open(DATA_DIR / f"data_microwave_859991539470_{snapshot.lower()}.json") as f:
        payload = json.load(f)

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
    with open(DATA_DIR / "data_microwave_859991569230.json") as f:
        payload = json.load(f)

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_online() is True
    assert mwo.get_cavity_state() == MicrowaveCavityState.Idle
    assert mwo.get_door_status() == MicrowaveDoorStatus.Closed
    assert mwo.get_cook_timer_state() == MicrowaveCookTimerState.Idle
    assert mwo.get_cook_time_remaining() == 0
    assert mwo.get_cavity_light() is False
    assert mwo.get_turntable_enabled() is True
    assert mwo.get_display_temperature_unit() == "C"
    assert mwo.get_cycle_count() == 1


async def test_delay_time_remaining(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    mwo = _microwave(appliances_manager)
    with open(DATA_DIR / "mock_data.json") as f:
        payload = json.load(f)[mwo.said]
    payload["attributes"]["Mwo_OperationStatusState"]["value"] = "12"
    payload["attributes"]["Mwo_TimeStatusDelayTimeRemaining"] = {
        "value": "54",
        "updateTime": 1,
    }

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_cavity_state() == MicrowaveCavityState.DelayedStart
    assert mwo.get_delay_time_remaining() == 54


async def test_captured_midi_steam_tourmaline_v2_fixture(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    """Fixture captured with tools/capture_fixtures.py from an idle W9."""
    mwo = _add_midi_microwave(
        appliances_manager, "DDM_COOKING_BI_MIDI_STEAM_TOURMALINE_V2"
    )
    with open(DATA_DIR / "data_microwave_859991569230-ab7d8258.json") as f:
        payload = json.load(f)

    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(mwo.said), payload=payload
    )
    assert await mwo.fetch_data()

    assert mwo.get_cavity_state() == MicrowaveCavityState.Idle
    assert mwo.get_door_status() == MicrowaveDoorStatus.Closed
    assert mwo.get_delay_time_remaining() == 0
    assert mwo.get_cook_time_remaining() == 0
    assert mwo.get_cycle_count() == 69


async def _microwave_with_cycles(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> Microwave:
    with open(
        DATA_DIR / "capability_DDM_COOKING_BI_MIDI_STEAM_TOURMALINE_V2.json"
    ) as f:
        data_model = json.load(f)
    aiointercept_mock.post(
        backend_selector.device_data_model_url, payload={"SAIDMWO1": data_model}
    )
    assert await unconnected_manager.connect()
    return _microwave(unconnected_manager)


@pytest.mark.parametrize(
    ["cycle", "arguments", "expected_json"],
    [
        (
            "modeEMEAMWOMicrowave",
            {"duration_seconds": 90, "power_watts": 800},
            {
                "Mwo_ModeSetCook": "1",
                "Mwo_TimeSetCookTimeSet": "90",
                "Mwo_CycleSetCookPowerWatts": "800",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            # by key, preheat off, with a delay
            "Mwo_ModeSetRegularConvectBakeManual",
            {"target_temp": 180, "preheat": False, "delay_seconds": 600},
            {
                "Mwo_ModeSetRegularConvectBake": "1",
                "Mwo_CycleSetTargetTemp": "1800",
                "Mwo_CycleSetPreheatOn": "0",
                "Mwo_TimeSetDelayTime": "600",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            "modeEMEAMWOTurboGrillMW",
            {"duration_seconds": 300},
            {
                "Mwo_ModeSetBroilAndGrill": "6",
                "Mwo_TimeSetCookTimeSet": "300",
                "Mwo_CycleSetCookPowerWatts": "350",
                "Mwo_CycleSetBroilLevel": "5",
                "Mwo_OperationSetOperations": "2",
            },
        ),
        (
            # no temperature: the microwave picks it
            "modeEMEAMWOSPECIALFUNCTIONSRising",
            {"duration_seconds": 3600},
            {
                "Mwo_CycleSetBreadProof": "1",
                "Mwo_TimeSetCookTimeSet": "3600",
                "Mwo_OperationSetOperations": "2",
            },
        ),
    ],
)
async def test_start_cycle(
    unconnected_manager: AppliancesManager,
    auth: Auth,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    cycle: str,
    arguments: dict,
    expected_json: dict,
):
    mwo = await _microwave_with_cycles(
        unconnected_manager, backend_selector, aiointercept_mock
    )
    url = backend_selector.appliance_command_url
    aiointercept_mock.post(url, payload={"status": "00"})

    result = await mwo.start_cycle(cycle, **arguments)

    assert result.status is CommandStatus.OK
    request = aiointercept_mock.requests[("POST", URL(url))][0]
    assert request.kwargs is not None
    sent = request.kwargs.get("json")
    assert isinstance(sent, dict)
    body = sent["body"]
    assert body == expected_json
    # The start operation must come last
    assert list(body)[-1] == "Mwo_OperationSetOperations"


async def test_start_cycle_rejects_unknown_cycles_and_values(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    mwo = await _microwave_with_cycles(
        unconnected_manager, backend_selector, aiointercept_mock
    )
    with pytest.raises(ValueError, match="Unknown cycle"):
        await mwo.start_cycle("nope")
    with pytest.raises(ValueError, match="one of"):
        await mwo.start_cycle("modeEMEAMWOMicrowave", power_watts=700)
    url = backend_selector.appliance_command_url
    assert ("POST", URL(url)) not in aiointercept_mock.requests


async def test_cycles_unknown_without_data_model(
    appliances_manager: AppliancesManager,
):
    mwo = _microwave(appliances_manager)
    assert mwo.get_cycles() is None
    with pytest.raises(ValueError, match="Unknown cycle"):
        await mwo.start_cycle("modeEMEAMWOMicrowave")
