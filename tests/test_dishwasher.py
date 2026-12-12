import pytest

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.dishwasher import CycleState, MachineState
from whirlpool.httpapi.dishwasher import Dishwasher as HttpDishwasher


def http_dishwasher(appliances_manager: AppliancesManager) -> HttpDishwasher:
    """Return the concrete HTTP API dishwasher for tests of private internals."""
    return appliances_manager._http_appliances_manager.dishwashers[0]


async def test_running_attributes_from_diagnostic_sample(
    appliances_manager: AppliancesManager,
) -> None:
    """Parse the running snapshot captured from JennAir JDTSS246GS0."""
    dishwasher = http_dishwasher(appliances_manager)

    assert dishwasher.get_machine_state() == MachineState.RunningMainCycle
    assert dishwasher.get_door_open() is False
    assert dishwasher.get_time_remaining() == 4593


async def test_idle_machine_state_from_diagnostic_sample(
    appliances_manager: AppliancesManager,
) -> None:
    """Map idle state 1 and open door observed in the JennAir capture."""
    dishwasher = http_dishwasher(appliances_manager)
    dishwasher._set_attribute("Cavity_OperationStatusMachineState", "1", 1795221095917)
    dishwasher._set_attribute("Cavity_OperationStatusDoorOpen", "1", 1795221095917)

    assert dishwasher.get_machine_state() == MachineState.Standby
    assert dishwasher.get_door_open() is True


@pytest.mark.parametrize("raw_state", [None, "", "8", "99"])
async def test_unconfirmed_machine_states_are_unknown(
    appliances_manager: AppliancesManager,
    raw_state: str | None,
) -> None:
    """Missing or unobserved states stay unmapped and observable in logs."""
    dishwasher = http_dishwasher(appliances_manager)
    if raw_state is None:
        dishwasher._data_dict["attributes"].pop("Cavity_OperationStatusMachineState")
    else:
        dishwasher._set_attribute("Cavity_OperationStatusMachineState", raw_state, 0)

    assert dishwasher.get_machine_state() is None


@pytest.mark.parametrize(
    ("raw_state", "expected"),
    [
        ("1", MachineState.Standby),
        ("2", MachineState.Setting),
        ("3", MachineState.RunningMainCycle),
        ("4", MachineState.Starting),
        ("5", MachineState.Delay),
        ("6", MachineState.DoorOpen),
        ("7", MachineState.Complete),
    ],
)
async def test_machine_state_lifecycle_mappings(
    appliances_manager: AppliancesManager,
    raw_state: str,
    expected: MachineState,
) -> None:
    """Map observed machine state values from the full JennAir cycle capture."""
    dishwasher = http_dishwasher(appliances_manager)
    dishwasher._set_attribute("Cavity_OperationStatusMachineState", raw_state, 0)

    assert dishwasher.get_machine_state() == expected


@pytest.mark.parametrize(
    ("raw_state", "expected"),
    [
        ("0", CycleState.NotActive),
        ("3", CycleState.MainWash),
        ("4", CycleState.Prewash),
        ("5", CycleState.Rinse),
        ("6", CycleState.Drying),
    ],
)
async def test_cycle_state_lifecycle_mappings(
    appliances_manager: AppliancesManager,
    raw_state: str,
    expected: CycleState,
) -> None:
    """Map captured dishwasher cycle phases without over-interpreting codes."""
    dishwasher = http_dishwasher(appliances_manager)
    dishwasher._set_attribute("Cavity_CycleStatusCycleState", raw_state, 0)

    assert dishwasher.get_cycle_state() == expected


async def test_completion_attributes_from_full_cycle_capture(
    appliances_manager: AppliancesManager,
) -> None:
    """Parse the observed completion batch from the JennAir cycle capture."""
    dishwasher = http_dishwasher(appliances_manager)
    dishwasher._set_attribute("Cavity_OperationStatusMachineState", "7", 0)
    dishwasher._set_attribute("Cavity_CycleStatusCycleState", "0", 0)
    dishwasher._data_dict["attributes"]["Cavity_CycleStatusCycleClean"] = {
        "value": "1",
        "updateTime": 0,
    }
    dishwasher._set_attribute("Cavity_TimeStatusEstTimeRemaining", "0", 0)

    assert dishwasher.get_machine_state() == MachineState.Complete
    assert dishwasher.get_cycle_state() == CycleState.NotActive
    assert dishwasher.get_cycle_clean() is True
    assert dishwasher.get_time_remaining() == 0


@pytest.mark.parametrize("raw_state", ["1", "2", "99"])
async def test_unconfirmed_cycle_states_are_unknown(
    appliances_manager: AppliancesManager,
    raw_state: str,
) -> None:
    """Cycle states without confirmed semantic labels stay unmapped."""
    dishwasher = http_dishwasher(appliances_manager)
    dishwasher._data_dict["attributes"]["Cavity_CycleStatusCycleState"] = {
        "value": raw_state,
        "updateTime": 0,
    }

    assert dishwasher.get_cycle_state() is None


async def test_unmapped_machine_state_is_logged_once(
    appliances_manager: AppliancesManager,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Repeated reads of one unknown state do not flood debug logs."""
    dishwasher = http_dishwasher(appliances_manager)
    caplog.set_level("DEBUG", logger="whirlpool.httpapi.dishwasher")
    dishwasher._set_attribute("Cavity_OperationStatusMachineState", "98", 0)

    assert dishwasher.get_machine_state() is None
    assert dishwasher.get_machine_state() is None
    assert caplog.text.count("Unmapped dishwasher machine state 98") == 1


async def test_delay_time_and_attributes_from_capture(
    appliances_manager: AppliancesManager,
) -> None:
    """Parse delay time and distinguish delay from door-open pause."""
    dishwasher = http_dishwasher(appliances_manager)
    dishwasher._set_attribute("Cavity_OperationStatusMachineState", "5", 0)
    dishwasher._set_attribute("Cavity_OperationStatusDoorOpen", "0", 0)
    dishwasher._data_dict["attributes"]["Cavity_TimeSetDelayTime"] = {
        "value": "11520",
        "updateTime": 0,
    }

    assert dishwasher.get_machine_state() == MachineState.Delay
    assert dishwasher.get_door_open() is False
    assert dishwasher.get_delay_time() == 11520

    dishwasher._set_attribute("Cavity_OperationStatusMachineState", "6", 0)
    dishwasher._set_attribute("Cavity_OperationStatusDoorOpen", "1", 0)
    assert dishwasher.get_machine_state() == MachineState.DoorOpen
    assert dishwasher.get_door_open() is True


async def test_unmapped_machine_state_is_logged(
    appliances_manager: AppliancesManager,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Unknown state codes are logged to make new samples discoverable."""
    from whirlpool.httpapi import dishwasher as dishwasher_module

    dishwasher_module._LOGGED_UNMAPPED_STATES.discard(("SAIDDISHWASHER1", "99"))
    dishwasher = http_dishwasher(appliances_manager)
    caplog.set_level("DEBUG", logger="whirlpool.httpapi.dishwasher")
    dishwasher._set_attribute("Cavity_OperationStatusMachineState", "99", 0)

    assert dishwasher.get_machine_state() is None
    assert f"Unmapped dishwasher machine state 99 for {dishwasher.said}" in caplog.text


async def test_unmapped_machine_state_logs_once_for_repeated_reads(
    appliances_manager: AppliancesManager,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Repeated reads of an unknown state do not flood debug logs."""
    dishwasher = http_dishwasher(appliances_manager)
    caplog.set_level("DEBUG", logger="whirlpool.httpapi.dishwasher")
    dishwasher._set_attribute("Cavity_OperationStatusMachineState", "96", 0)

    assert dishwasher.get_machine_state() is None
    assert dishwasher.get_machine_state() is None
    assert caplog.text.count("Unmapped dishwasher machine state 96") == 1


async def test_unmapped_cycle_state_is_logged(
    appliances_manager: AppliancesManager,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Unknown cycle state codes are logged for future evidence gathering."""
    from whirlpool.httpapi import dishwasher as dishwasher_module

    dishwasher_module._LOGGED_UNMAPPED_CYCLE_STATES.discard(("SAIDDISHWASHER1", "99"))
    dishwasher = http_dishwasher(appliances_manager)
    caplog.set_level("DEBUG", logger="whirlpool.httpapi.dishwasher")
    dishwasher._data_dict["attributes"]["Cavity_CycleStatusCycleState"] = {
        "value": "99",
        "updateTime": 0,
    }

    assert dishwasher.get_cycle_state() is None
    assert f"Unmapped dishwasher cycle state 99 for {dishwasher.said}" in caplog.text


async def test_unmapped_cycle_state_logs_once_for_repeated_reads(
    appliances_manager: AppliancesManager,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Repeated reads of an unknown cycle state do not flood debug logs."""
    dishwasher = http_dishwasher(appliances_manager)
    caplog.set_level("DEBUG", logger="whirlpool.httpapi.dishwasher")
    dishwasher._data_dict["attributes"]["Cavity_CycleStatusCycleState"] = {
        "value": "96",
        "updateTime": 0,
    }

    assert dishwasher.get_cycle_state() is None
    assert dishwasher.get_cycle_state() is None
    assert caplog.text.count("Unmapped dishwasher cycle state 96") == 1


async def test_dishwasher_model_is_not_classified_as_washer(
    appliances_manager: AppliancesManager,
) -> None:
    """Dishwashers (dishes) must not be exposed as clothes washers (laundry)."""
    dishwasher = appliances_manager.dishwashers[0]

    assert dishwasher.appliance_info.category == "Dishwasher"
    assert (
        dishwasher.appliance_info.raw_info["DATA_MODEL_KEY"]
        == "DDM_DISHWASHER_JA_DISH17_246_V1"
    )
    assert dishwasher not in appliances_manager.washers


async def test_real_dishwasher_model_key_is_classified_as_dishwasher(
    appliances_manager: AppliancesManager,
) -> None:
    """The live JennAir model key is classified as a dishwasher, not washer."""
    manager = appliances_manager._http_appliances_manager
    appliance = dict(manager.all_appliances["SAIDDISHWASHER1"].appliance_info.raw_info)
    appliance["CATEGORY_NAME"] = "Other"
    appliance["SAID"] = "SAIDDISHWASHERMODELKEY1"

    manager._add_appliance(appliance)

    assert manager.dishwashers[-1].said == "SAIDDISHWASHERMODELKEY1"
    assert all(washer.said != "SAIDDISHWASHERMODELKEY1" for washer in manager.washers)
