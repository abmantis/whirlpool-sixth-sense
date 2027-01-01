from unittest.mock import AsyncMock

import pytest

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.httpapi.washer import Washer
from whirlpool.types import CommandResult, CommandStatus
from whirlpool.washer import MachineState


async def test_attributes(appliances_manager: AppliancesManager):
    washer = appliances_manager.washers[0]

    assert washer.get_machine_state() == MachineState.Standby
    assert washer.get_cycle_status_sensing() is False
    assert washer.get_cycle_status_filling() is False
    assert washer.get_cycle_status_soaking() is False
    assert washer.get_cycle_status_washing() is False
    assert washer.get_cycle_status_rinsing() is False
    assert washer.get_cycle_status_spinning() is False
    assert washer.get_dispense_1_level() == 4
    assert washer.get_dispense_2_level() is None
    assert washer.get_door_open() is True
    assert washer.get_time_remaining() == 4080


async def test_remote_control_enabled(appliances_manager: AppliancesManager):
    washer = appliances_manager.washers[0]
    assert washer.get_remote_control_enabled() is False

    raw_data = washer.get_raw_data()
    assert raw_data is not None
    raw_data["attributes"].pop("XCat_RemoteSetRemoteControlEnable")
    assert washer.get_remote_control_enabled() is None


async def test_secondary_dispenser_level(appliances_manager: AppliancesManager):
    washer = appliances_manager.washers[0]
    assert isinstance(washer, Washer)
    assert washer.get_dispense_2_level() is None
    assert washer.get_dispense_1_level() == 4

    raw_data = washer.get_raw_data()
    assert raw_data is not None
    raw_data["attributes"]["WashCavity_OpStatusBulkDispense2Level"] = {
        "value": "0",
        "updateTime": 0,
    }
    washer.update_attributes({"WashCavity_OpStatusBulkDispense2Level": 7}, 1)

    assert washer.get_dispense_2_level() == 7
    assert washer.get_dispense_1_level() == 4


async def test_supports_dispense_level(appliances_manager: AppliancesManager):
    assert appliances_manager.washers[0].supports_dispense_level() is True


async def test_cycle_control_is_not_supported(appliances_manager: AppliancesManager):
    washer = appliances_manager.washers[0]
    assert washer.supports_cycle_control() is False
    assert washer.get_supported_cycles() is None
    assert washer.get_cycle_name() is None
    assert washer.get_delay_range() is None
    assert washer.get_cycle_options("normal") is None
    assert (await washer.start_cycle("normal")).status is CommandStatus.FAILED
    assert (await washer.cancel_cycle()).status is CommandStatus.FAILED


@pytest.fixture
def option_washer(
    appliances_manager: AppliancesManager, monkeypatch: pytest.MonkeyPatch
) -> tuple[Washer, AsyncMock]:
    washer = appliances_manager.washers[0]
    assert isinstance(washer, Washer)
    monkeypatch.setattr(washer.appliance_info, "model_number", "WFW9620HBK3")
    send = AsyncMock(return_value=CommandResult(CommandStatus.OK))
    monkeypatch.setattr(washer, "send_attributes", send)
    raw = washer.get_raw_data()
    assert raw is not None
    raw["attributes"] = {
        "WashCavity_CycleSetCycleSelect": {"value": "5"},
        "WashCavity_CycleSetTemperature": {"value": "0"},
        "WashCavity_ChangeStatusTemperature": {"value": "1"},
        "WashCavity_CycleSetSpinSpeed": {"value": "0"},
        "WashCavity_ChangeStatusSpinSpeed": {"value": "1"},
        "WashCavity_CycleSetSoilLevel": {"value": "0"},
        "WashCavity_ChangeStatusSoilLevel": {"value": "1"},
        "WashCavity_CycleSetExtraRinseSelect": {"value": "0"},
        "WashCavity_ChangeStatusExtraRinse": {"value": "1"},
        "WashCavity_CycleSetPresoakTimed": {"value": "0"},
        "WashCavity_ChangeStatusPresoakTimed": {"value": "1"},
    }
    return washer, send


@pytest.mark.parametrize(
    ("name", "attribute", "option", "wire"),
    [
        ("temperature", "Temperature", "cold", "0"),
        ("temperature", "Temperature", "cool", "1"),
        ("temperature", "Temperature", "warm", "2"),
        ("temperature", "Temperature", "hot", "3"),
        ("temperature", "Temperature", "extra_hot", "4"),
        ("spin_speed", "SpinSpeed", "off", "0"),
        ("spin_speed", "SpinSpeed", "low", "2"),
        ("spin_speed", "SpinSpeed", "medium", "3"),
        ("spin_speed", "SpinSpeed", "high", "4"),
        ("spin_speed", "SpinSpeed", "extra_high", "5"),
        ("soil_level", "SoilLevel", "light", "0"),
        ("soil_level", "SoilLevel", "normal", "1"),
        ("soil_level", "SoilLevel", "heavy", "2"),
        ("extra_rinse", "ExtraRinseSelect", "off", "0"),
        ("extra_rinse", "ExtraRinseSelect", "on", "1"),
        ("presoak", "PresoakTimed", "off", "0"),
        ("presoak", "PresoakTimed", "30_min", "1800"),
        ("presoak", "PresoakTimed", "1_hour", "3600"),
        ("presoak", "PresoakTimed", "8_hour", "28800"),
        ("presoak", "PresoakTimed", 0, "0"),
        ("presoak", "PresoakTimed", 1800, "1800"),
        ("presoak", "PresoakTimed", 3600, "3600"),
        ("presoak", "PresoakTimed", 28800, "28800"),
    ],
)
async def test_set_option(
    option_washer: tuple[Washer, AsyncMock],
    name: str,
    attribute: str,
    option: str | int,
    wire: str,
) -> None:
    washer, send = option_washer
    result = await getattr(washer, f"set_{name}")(option)
    assert result.status is CommandStatus.OK
    send.assert_awaited_once_with({f"WashCavity_CycleSet{attribute}": wire})


@pytest.mark.parametrize(
    ("name", "flag", "option"),
    [
        ("temperature", "Temperature", "cool"),
        ("spin_speed", "SpinSpeed", "low"),
        ("soil_level", "SoilLevel", "normal"),
        ("extra_rinse", "ExtraRinse", "on"),
        ("presoak", "PresoakTimed", "30_min"),
    ],
)
@pytest.mark.parametrize("value", [None, "0", "2"])
async def test_option_requires_change_status(
    option_washer: tuple[Washer, AsyncMock],
    name: str,
    flag: str,
    option: str,
    value: str | None,
) -> None:
    washer, send = option_washer
    raw = washer.get_raw_data()
    assert raw is not None
    key = f"WashCavity_ChangeStatus{flag}"
    if value is None:
        del raw["attributes"][key]
    else:
        raw["attributes"][key]["value"] = value
    result = await getattr(washer, f"set_{name}")(option)
    assert result.status is CommandStatus.FAILED
    send.assert_not_awaited()


@pytest.mark.parametrize("cycle", [None, "0", "8", "20", "45", "unknown"])
async def test_unsupported_cycle(
    option_washer: tuple[Washer, AsyncMock], cycle: str | None
) -> None:
    washer, send = option_washer
    raw = washer.get_raw_data()
    assert raw is not None
    key = "WashCavity_CycleSetCycleSelect"
    if cycle is None:
        del raw["attributes"][key]
    else:
        raw["attributes"][key]["value"] = cycle
    assert (await washer.set_temperature("warm")).status is CommandStatus.FAILED
    send.assert_not_awaited()


@pytest.mark.parametrize(
    ("cycle", "name", "option"),
    [
        ("3", "temperature", "cold"),
        ("48", "presoak", "off"),
        ("18", "spin_speed", "low"),
        ("5", "temperature", "boiling"),
        ("5", "spin_speed", "1"),
        ("5", "soil_level", "high"),
        ("5", "extra_rinse", True),
        ("5", "presoak", False),
        ("5", "presoak", 900),
        ("5", "presoak", "1800"),
    ],
)
async def test_rejected_option(
    option_washer: tuple[Washer, AsyncMock], cycle: str, name: str, option: str | int
) -> None:
    washer, send = option_washer
    raw = washer.get_raw_data()
    assert raw is not None
    raw["attributes"]["WashCavity_CycleSetCycleSelect"]["value"] = cycle
    with pytest.raises(ValueError):
        await getattr(washer, f"set_{name}")(option)
    send.assert_not_awaited()


async def test_option_requires_known_model_and_attribute(
    option_washer: tuple[Washer, AsyncMock],
) -> None:
    washer, send = option_washer
    raw = washer.get_raw_data()
    assert raw is not None
    del raw["attributes"]["WashCavity_CycleSetTemperature"]
    assert (await washer.set_temperature("warm")).status is CommandStatus.FAILED
    washer.appliance_info.model_number = "WTW8127LW1"
    assert (await washer.set_spin_speed("high")).status is CommandStatus.FAILED
    send.assert_not_awaited()


async def test_option_preserves_refusal(
    option_washer: tuple[Washer, AsyncMock],
) -> None:
    washer, send = option_washer
    send.return_value = CommandResult(CommandStatus.REFUSED)
    assert await washer.set_temperature("cold") is send.return_value
