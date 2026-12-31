from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.httpapi.washer import Washer
from whirlpool.types import CommandStatus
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
