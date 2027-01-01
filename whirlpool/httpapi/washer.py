import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import override

from ..appliance import gated_set
from ..types import CommandResult, CommandStatus
from ..washer import CycleOption, MachineState
from ..washer import Washer as BaseWasher
from .appliance import Appliance
from .capabilities import WasherCapabilityProfile

LOGGER = logging.getLogger(__name__)

ATTR_CYCLE_STATUS_SENSING = "WashCavity_CycleStatusSensing"
ATTR_CYCLE_STATUS_FILLING = "WashCavity_CycleStatusFilling"
ATTR_CYCLE_STATUS_SOAKING = "WashCavity_CycleStatusSoaking"
ATTR_CYCLE_STATUS_WASHING = "WashCavity_CycleStatusWashing"
ATTR_CYCLE_STATUS_RINSING = "WashCavity_CycleStatusRinsing"
ATTR_CYCLE_STATUS_SPINNING = "WashCavity_CycleStatusSpinning"
ATTR_CYCLE_STATUS_MACHINE_STATE = "Cavity_CycleStatusMachineState"
ATTR_CYCLE_STATUS_TIME_REMAINING = "Cavity_TimeStatusEstTimeRemaining"

ATTR_DISPENSE_1_LEVEL = "WashCavity_OpStatusBulkDispense1Level"
ATTR_DISPENSE_2_LEVEL = "WashCavity_OpStatusBulkDispense2Level"
ATTR_DOOR_OPEN = "Cavity_OpStatusDoorOpen"
ATTR_REMOTE_CONTROL_ENABLE = "XCat_RemoteSetRemoteControlEnable"

# WFW9620HBK3 DDM, WashCavity.CapabilityData. Cycle IDs and option
# enumerations vary by model. Only captured wash cycles are eligible.
_WASH_CYCLES = {
    "1",
    "2",
    "3",
    "4",
    "5",
    "10",
    "11",
    "16",
    "18",
    "22",
    "24",
    "44",
    "46",
    "47",
    "48",
    "49",
    "50",
    "52",
    "53",
    "54",
    "65",
    "67",
    "68",
    "69",
    "70",
    "82",
    "84",
    "85",
    "86",
    "87",
    "88",
    "90",
    "91",
    "92",
    "93",
}
_SANITIZE = {"3", "48", "69", "86", "92"}
_REGULAR = {"1", "2", "3", "4", "18"}


@dataclass(frozen=True)
class _Option:
    attribute: str
    change_status: str
    values: dict[str, str]


_OPTIONS = {
    CycleOption.WashTemperature: _Option(
        "WashCavity_CycleSetTemperature",
        "WashCavity_ChangeStatusTemperature",
        {"cold": "0", "cool": "1", "warm": "2", "hot": "3", "extra_hot": "4"},
    ),
    CycleOption.SpinSpeed: _Option(
        "WashCavity_CycleSetSpinSpeed",
        "WashCavity_ChangeStatusSpinSpeed",
        {"off": "0", "low": "2", "medium": "3", "high": "4", "extra_high": "5"},
    ),
    CycleOption.SoilLevel: _Option(
        "WashCavity_CycleSetSoilLevel",
        "WashCavity_ChangeStatusSoilLevel",
        {"light": "0", "normal": "1", "heavy": "2"},
    ),
    CycleOption.ExtraRinse: _Option(
        "WashCavity_CycleSetExtraRinseSelect",
        "WashCavity_ChangeStatusExtraRinse",
        {"off": "0", "on": "1"},
    ),
    CycleOption.PreSoak: _Option(
        "WashCavity_CycleSetPresoakTimed",
        "WashCavity_ChangeStatusPresoakTimed",
        {"off": "0", "30_min": "1800", "1_hour": "3600", "8_hour": "28800"},
    ),
}


ATTRVAL_MACHINE_STATE_STANDBY = "0"
ATTRVAL_MACHINE_STATE_SETTING = "1"
ATTRVAL_MACHINE_STATE_DELAY_COUNT_DOWN_MODE = "2"
ATTRVAL_MACHINE_STATE_DELAY_PAUSE = "3"
ATTRVAL_MACHINE_STATE_SMART_DELAY = "4"
ATTRVAL_MACHINE_STATE_SMART_GRID_PAUSE = "5"
ATTRVAL_MACHINE_STATE_PAUSE = "6"
ATTRVAL_MACHINE_STATE_RUNNING_MAIN_CYCLE = "7"
ATTRVAL_MACHINE_STATE_RUNNING_POST_CYCLE = "8"
ATTRVAL_MACHINE_STATE_EXCEPTIONS = "9"
ATTRVAL_MACHINE_STATE_COMPLETE = "10"
ATTRVAL_MACHINE_STATE_POWER_FAILURE = "11"
ATTRVAL_MACHINE_STATE_SERVICE_DIAGNOSTIC = "12"
ATTRVAL_MACHINE_STATE_FACTORY_DIAGNOSTIC = "13"
ATTRVAL_MACHINE_STATE_LIFE_TEST = "14"
ATTRVAL_MACHINE_STATE_CUSTOMER_FOCUS_MODE = "15"
ATTRVAL_MACHINE_STATE_DEMO_MODE = "16"
ATTRVAL_MACHINE_STATE_HARD_STOP_OR_ERROR = "17"
ATTRVAL_MACHINE_STATE_SYSTEM_INIT = "18"

MACHINE_STATE_MAP = {
    ATTRVAL_MACHINE_STATE_STANDBY: MachineState.Standby,
    ATTRVAL_MACHINE_STATE_SETTING: MachineState.Setting,
    ATTRVAL_MACHINE_STATE_DELAY_COUNT_DOWN_MODE: MachineState.DelayCountdownMode,
    ATTRVAL_MACHINE_STATE_DELAY_PAUSE: MachineState.DelayPause,
    ATTRVAL_MACHINE_STATE_SMART_DELAY: MachineState.SmartDelay,
    ATTRVAL_MACHINE_STATE_SMART_GRID_PAUSE: MachineState.SmartGridPause,
    ATTRVAL_MACHINE_STATE_PAUSE: MachineState.Pause,
    ATTRVAL_MACHINE_STATE_RUNNING_MAIN_CYCLE: MachineState.RunningMainCycle,
    ATTRVAL_MACHINE_STATE_RUNNING_POST_CYCLE: MachineState.RunningPostCycle,
    ATTRVAL_MACHINE_STATE_EXCEPTIONS: MachineState.Exceptions,
    ATTRVAL_MACHINE_STATE_COMPLETE: MachineState.Complete,
    ATTRVAL_MACHINE_STATE_POWER_FAILURE: MachineState.PowerFailure,
    ATTRVAL_MACHINE_STATE_SERVICE_DIAGNOSTIC: MachineState.ServiceDiagnostic,
    ATTRVAL_MACHINE_STATE_FACTORY_DIAGNOSTIC: MachineState.FactoryDiagnostic,
    ATTRVAL_MACHINE_STATE_LIFE_TEST: MachineState.LifeTest,
    ATTRVAL_MACHINE_STATE_CUSTOMER_FOCUS_MODE: MachineState.CustomerFocusMode,
    ATTRVAL_MACHINE_STATE_DEMO_MODE: MachineState.DemoMode,
    ATTRVAL_MACHINE_STATE_HARD_STOP_OR_ERROR: MachineState.HardStopOrError,
    ATTRVAL_MACHINE_STATE_SYSTEM_INIT: MachineState.SystemInit,
}


class Washer(BaseWasher, Appliance[WasherCapabilityProfile]):
    @override
    def get_machine_state(self) -> MachineState | None:
        state_raw = self._get_attribute(ATTR_CYCLE_STATUS_MACHINE_STATE)
        if state_raw is None:
            return None
        return MACHINE_STATE_MAP.get(state_raw, None)

    @override
    def get_cycle_status_sensing(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CYCLE_STATUS_SENSING))

    @override
    def get_cycle_status_filling(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CYCLE_STATUS_FILLING))

    @override
    def get_cycle_status_soaking(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CYCLE_STATUS_SOAKING))

    @override
    def get_cycle_status_washing(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CYCLE_STATUS_WASHING))

    @override
    def get_cycle_status_rinsing(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CYCLE_STATUS_RINSING))

    @override
    def get_cycle_status_spinning(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CYCLE_STATUS_SPINNING))

    @override
    def get_dispense_1_level(self) -> int | None:
        return self._get_int_attribute(ATTR_DISPENSE_1_LEVEL)

    @override
    def get_dispense_2_level(self) -> int | None:
        return self._get_int_attribute(ATTR_DISPENSE_2_LEVEL)

    @override
    def supports_dispense_level(self) -> bool:
        return True

    @override
    def get_door_open(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_DOOR_OPEN))

    @override
    def get_time_remaining(self) -> int | None:
        return self._get_int_attribute(ATTR_CYCLE_STATUS_TIME_REMAINING)

    @override
    def get_cycle_time_complete(self) -> int | None:
        return None

    @override
    def get_remote_control_enabled(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_REMOTE_CONTROL_ENABLE))

    @override
    def supports_cycle_control(self) -> bool:
        return False

    @override
    def get_supported_cycles(self) -> list[str] | None:
        return None

    @override
    def get_cycle_name(self) -> str | None:
        return None

    @override
    def get_delay_range(self) -> tuple[int, int, int] | None:
        return None

    @override
    def get_cycle_options(
        self, cycle: str
    ) -> dict[CycleOption, tuple[str, ...]] | None:
        return None

    @override
    async def start_cycle(
        self,
        cycle: str,
        delay_seconds: int = 0,
        options: Mapping[CycleOption, str] | None = None,
    ) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    async def cancel_cycle(self) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    def _supports_option_writes(self) -> bool:
        return self.appliance_info.model_number == "WFW9620HBK3"

    @gated_set(_supports_option_writes, "washer option controls")
    async def _set_option(self, key: CycleOption, option: str | int) -> CommandResult:
        spec = _OPTIONS[key]
        if key is CycleOption.PreSoak and type(option) is int:
            wire = str(option)
            if wire not in spec.values.values():
                raise ValueError(f"Invalid presoak duration: {option}")
        elif isinstance(option, str) and option in spec.values:
            wire = spec.values[option]
        else:
            raise ValueError(f"Invalid {key.name} option: {option!r}")

        cycle = self._get_attribute("WashCavity_CycleSetCycleSelect")
        if (
            cycle not in _WASH_CYCLES
            or self._get_attribute(spec.attribute) not in spec.values.values()
            or self._get_attribute(spec.change_status) != "1"
        ):
            return CommandResult(CommandStatus.FAILED)

        if cycle in _SANITIZE and (
            key is CycleOption.PreSoak
            or (key is CycleOption.WashTemperature and option != "extra_hot")
        ):
            raise ValueError(f"{key.name} {option!r} unavailable on Sanitize")
        if cycle in _REGULAR and key is CycleOption.SpinSpeed and option == "low":
            raise ValueError("Low spin speed unavailable on Regular")
        return await self.send_attributes({spec.attribute: wire})

    @override
    async def set_temperature(self, option: str) -> CommandResult:
        return await self._set_option(CycleOption.WashTemperature, option)

    @override
    async def set_spin_speed(self, option: str) -> CommandResult:
        return await self._set_option(CycleOption.SpinSpeed, option)

    @override
    async def set_soil_level(self, option: str) -> CommandResult:
        return await self._set_option(CycleOption.SoilLevel, option)

    @override
    async def set_extra_rinse(self, option: str) -> CommandResult:
        return await self._set_option(CycleOption.ExtraRinse, option)

    @override
    async def set_presoak(self, option: str | int) -> CommandResult:
        return await self._set_option(CycleOption.PreSoak, option)
