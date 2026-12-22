"""Microwave on the HTTP (legacy) API."""

import logging
from typing import override

from ..appliance import gated_set
from ..cycle import Cycle, cycle_attributes
from ..microwave import (
    HoodFanSpeed,
    HoodLightColor,
    HoodLightLevel,
    MicrowaveCavityState,
    MicrowaveCookTimerState,
    MicrowaveDoorStatus,
    Recipe,
)
from ..microwave import (
    Microwave as BaseMicrowave,
)
from ..types import CommandResult, CommandStatus
from .appliance import Appliance
from .capabilities import (
    ATTR_HOOD_FAN_SPEED,
    ATTR_HOOD_LIGHT,
    MicrowaveCapabilityProfile,
)
from .oven import KitchenTimer

LOGGER = logging.getLogger(__name__)

ATTR_PREFIX = "Mwo_"

ATTR_CONTROL_LOCK = "Sys_OperationSetControlLock"
ATTR_SABBATH_MODE = "Sys_OperationSetSabbathModeEnabled"
ATTR_TEMP_UNITS = "Sys_DisplaySetTempUnits"

ATTR_STATUS_STATE = ATTR_PREFIX + "OperationStatusState"
ATTR_COOK_TIME_STATE = ATTR_PREFIX + "OperationStatusCookTimeState"
ATTR_DOOR_OPEN = ATTR_PREFIX + "OperationStatusDoorOpen"
ATTR_LIGHT = ATTR_PREFIX + "DisplaySetLightOn"
ATTR_DISPLAY_TEMP = ATTR_PREFIX + "DisplayStatusDisplayTemp"
ATTR_TURNTABLE = ATTR_PREFIX + "CycleSetTurntable"
ATTR_COOK_POWER_WATTS = ATTR_PREFIX + "CycleSetCookPowerWatts"
ATTR_COOK_TIME_SET = ATTR_PREFIX + "TimeSetCookTimeSet"
ATTR_COOK_TIME_REMAINING = ATTR_PREFIX + "TimeStatusCookTimeRemaining"
ATTR_COOK_TIME_ELAPSED = ATTR_PREFIX + "TimeStatusCycleTimeElapsed"
ATTR_ODOMETER = ATTR_PREFIX + "CycleStatusOdometer"
ATTR_SET_OPERATIONS = ATTR_PREFIX + "OperationSetOperations"
ATTR_DELAY_TIME_REMAINING = ATTR_PREFIX + "TimeStatusDelayTimeRemaining"

ATTRVAL_STATE_IDLE = "0"
ATTRVAL_STATE_PREHEATING = "1"
ATTRVAL_STATE_PROGRAMMING = "2"  # cycle being set up, a few seconds before start
ATTRVAL_STATE_COOKING = "4"
# Door open, with or without a cycle in progress: see get_cavity_state()
ATTRVAL_STATE_DOOR_OPEN = "7"
# Preheat target reached, waiting for the user ("WaitAddFood" in the data model)
ATTRVAL_STATE_PREHEAT_REACHED = "8"
# Cycle started with a delay, waiting for its start time
ATTRVAL_STATE_DELAYED_START = "12"
ATTRVAL_STATE_COMPLETED = "13"  # shown for a few seconds at the end of a cycle
ATTRVAL_OPERATION_CANCEL = "1"  # same code as the HTTP oven cavity
ATTRVAL_OPERATION_START = "2"  # same code as the HTTP oven cavity

CAVITY_STATE_MAP = {
    ATTRVAL_STATE_IDLE: MicrowaveCavityState.Idle,
    ATTRVAL_STATE_PREHEATING: MicrowaveCavityState.Preheating,
    ATTRVAL_STATE_PROGRAMMING: MicrowaveCavityState.Idle,
    ATTRVAL_STATE_COOKING: MicrowaveCavityState.Cooking,
    ATTRVAL_STATE_PREHEAT_REACHED: MicrowaveCavityState.PreheatReached,
    ATTRVAL_STATE_DELAYED_START: MicrowaveCavityState.DelayedStart,
    ATTRVAL_STATE_COMPLETED: MicrowaveCavityState.Completed,
}

# Cook timer states that mean a cycle is in progress. With the door open (state 7)
# the cook timer tells a paused cycle from an idle microwave. "1" (running) is
# included because the timer can lag behind the door opening.
COOK_TIMER_IN_CYCLE = {"1", "2"}
# Cook timer states that mean no cycle is in progress
COOK_TIMER_NOT_IN_CYCLE = {"0", "3"}

COOK_TIMER_STATE_MAP = {
    "0": MicrowaveCookTimerState.Idle,
    "1": MicrowaveCookTimerState.Running,
    "2": MicrowaveCookTimerState.Paused,
    "3": MicrowaveCookTimerState.Completed,
}

# "1" is not mapped: it looks like a panel preference, values stay in Celsius
TEMP_UNITS_MAP = {"0": "C"}


def _raw_value[T](values: dict[str, T], wanted: T) -> str | None:
    return next((raw for raw, value in values.items() if value is wanted), None)


class Microwave(BaseMicrowave, Appliance[MicrowaveCapabilityProfile]):
    @property
    def _hood_fan_speeds(self) -> dict[str, HoodFanSpeed]:
        profile = self.capability_profile
        return profile.hood_fan_speeds if profile else {}

    @property
    def _hood_light_levels(self) -> dict[str, HoodLightLevel]:
        profile = self.capability_profile
        return profile.hood_light_levels if profile else {}

    @override
    def get_cavity_state(self) -> MicrowaveCavityState | None:
        state_raw = self._get_attribute(ATTR_STATUS_STATE)
        if state_raw is None:
            return None
        if state_raw == ATTRVAL_STATE_DOOR_OPEN:
            timer_raw = self._get_attribute(ATTR_COOK_TIME_STATE)
            if timer_raw in COOK_TIMER_IN_CYCLE:
                return MicrowaveCavityState.Paused
            if timer_raw in COOK_TIMER_NOT_IN_CYCLE:
                return MicrowaveCavityState.Idle
            # Missing or unknown timer state: can't tell paused from idle
            LOGGER.debug("Unknown cook timer state with door open: %s", timer_raw)
            return None
        state = CAVITY_STATE_MAP.get(state_raw)
        if state is None:
            LOGGER.debug("Unknown microwave state: %s", state_raw)
        return state

    @override
    def get_door_status(self) -> MicrowaveDoorStatus | None:
        door_open = self.attr_value_to_bool(self._get_attribute(ATTR_DOOR_OPEN))
        if door_open is None:
            return None
        return MicrowaveDoorStatus.Open if door_open else MicrowaveDoorStatus.Closed

    @override
    def get_door_locked(self) -> bool | None:
        return None

    @override
    def get_cavity_light(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_LIGHT))

    @override
    async def set_cavity_light(self, on: bool) -> CommandResult:
        return await self.send_attributes({ATTR_LIGHT: self.bool_to_attr_value(on)})

    @override
    def get_display_temperature(self) -> float | None:
        reported_temp = self._get_int_attribute(ATTR_DISPLAY_TEMP)
        if reported_temp is None or reported_temp == 0:
            return None
        # 1/10ths of a degree, like the HTTP ovens
        return reported_temp / 10

    @override
    def get_display_temperature_unit(self) -> str | None:
        return TEMP_UNITS_MAP.get(self._get_attribute(ATTR_TEMP_UNITS) or "")

    @override
    def get_turntable_enabled(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_TURNTABLE))

    @override
    def get_active_recipe_id(self) -> str | None:
        return None

    @override
    def get_recipe_execution_state(self) -> str | None:
        return None

    @override
    async def set_cook(
        self,
        recipe: Recipe,
        duration_seconds: int,
        power_level: int | None = None,
    ) -> CommandResult:
        LOGGER.error("Starting a cook cycle is not supported on the HTTP API")
        return CommandResult(CommandStatus.FAILED)

    @override
    async def stop_cook(self) -> CommandResult:
        return await self.send_attributes(
            {ATTR_SET_OPERATIONS: ATTRVAL_OPERATION_CANCEL}
        )

    @override
    def get_cycles(self) -> tuple[Cycle, ...] | None:
        if self.capability_profile is None:
            return None
        return self.capability_profile.cycles

    @override
    async def start_cycle(
        self,
        cycle: Cycle | str,
        *,
        duration_seconds: int | None = None,
        target_temp: float | None = None,
        power_watts: int | None = None,
        preheat: bool | None = None,
        delay_seconds: int | None = None,
    ) -> CommandResult:
        if isinstance(cycle, str):
            found = next(
                (c for c in self.get_cycles() or () if cycle in (c.key, c.name)),
                None,
            )
            if found is None:
                raise ValueError(f"Unknown cycle {cycle!r}")
            cycle = found
        attrs = cycle_attributes(
            cycle,
            ATTR_PREFIX,
            duration_seconds=duration_seconds,
            target_temp=target_temp,
            power_watts=power_watts,
            preheat=preheat,
            delay_seconds=delay_seconds,
        )
        # Must come last: the start applies the values above
        attrs[ATTR_SET_OPERATIONS] = ATTRVAL_OPERATION_START
        return await self.send_attributes(attrs)

    @override
    def get_mwo_power_level(self) -> int | None:
        # The HTTP API reports the power in watts, not as a percentage
        return None

    @override
    def get_cook_power_watts(self) -> int | None:
        return self._get_int_attribute(ATTR_COOK_POWER_WATTS)

    @override
    def get_cook_timer_state(self) -> MicrowaveCookTimerState | None:
        state_raw = self._get_attribute(ATTR_COOK_TIME_STATE)
        if state_raw is None:
            return None
        state = COOK_TIMER_STATE_MAP.get(state_raw)
        if state is None:
            LOGGER.debug("Unknown microwave cook timer state: %s", state_raw)
        return state

    @override
    def get_cook_timer_total_seconds(self) -> int | None:
        return self._get_int_attribute(ATTR_COOK_TIME_SET)

    @override
    def get_cook_timer_time_complete(self) -> int | None:
        return None

    @override
    def get_cook_time_remaining(self) -> int | None:
        return self._get_int_attribute(ATTR_COOK_TIME_REMAINING)

    @override
    def get_cook_time_elapsed(self) -> int | None:
        return self._get_int_attribute(ATTR_COOK_TIME_ELAPSED)

    @override
    def get_cycle_count(self) -> int | None:
        return self._get_int_attribute(ATTR_ODOMETER)

    @override
    def get_kitchen_timer(self, timer_id: int = 1) -> KitchenTimer:
        return KitchenTimer(appliance=self, timer_id=timer_id)

    @override
    def get_delay_time_remaining(self) -> int | None:
        return self._get_int_attribute(ATTR_DELAY_TIME_REMAINING)

    @override
    def supports_hood_fan(self) -> bool:
        return bool(self._hood_fan_speeds)

    @override
    def supports_hood_light_level(self) -> bool:
        return bool(self._hood_light_levels)

    @override
    def supports_hood_light_color(self) -> bool:
        return False

    @override
    def get_hood_light_levels(self) -> set[HoodLightLevel]:
        return set(self._hood_light_levels.values())

    @override
    def get_hood_light_level(self) -> HoodLightLevel | None:
        if not self.supports_hood_light_level():
            return None
        level_raw = self._get_attribute(ATTR_HOOD_LIGHT)
        if level_raw is None:
            return None
        level = self._hood_light_levels.get(level_raw)
        if level is None:
            LOGGER.debug("Unknown hood light level: %s", level_raw)
        return level

    @override
    @gated_set(supports_hood_light_level, "hood light")
    async def set_hood_light_level(self, level: HoodLightLevel) -> CommandResult:
        level_raw = _raw_value(self._hood_light_levels, level)
        if level_raw is None:
            raise ValueError(
                f"hood light level {level.value!r} is not supported by {self.said}"
            )
        return await self.send_attributes({ATTR_HOOD_LIGHT: level_raw})

    @override
    def get_hood_light_color(self) -> HoodLightColor | None:
        return None

    @override
    async def set_hood_light_color(self, color: HoodLightColor) -> CommandResult:
        LOGGER.error("Hood light color is not supported on the HTTP API")
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_hood_fan_speeds(self) -> set[HoodFanSpeed]:
        return set(self._hood_fan_speeds.values())

    @override
    def get_hood_fan_speed(self) -> HoodFanSpeed | None:
        if not self.supports_hood_fan():
            return None
        speed_raw = self._get_attribute(ATTR_HOOD_FAN_SPEED)
        if speed_raw is None:
            return None
        speed = self._hood_fan_speeds.get(speed_raw)
        if speed is None:
            LOGGER.debug("Unknown hood fan speed: %s", speed_raw)
        return speed

    @override
    @gated_set(supports_hood_fan, "hood fan")
    async def set_hood_fan_speed(self, speed: HoodFanSpeed) -> CommandResult:
        speed_raw = _raw_value(self._hood_fan_speeds, speed)
        if speed_raw is None:
            raise ValueError(
                f"hood fan speed {speed.value!r} is not supported by {self.said}"
            )
        return await self.send_attributes({ATTR_HOOD_FAN_SPEED: speed_raw})

    @override
    def get_remote_start_enabled(self) -> bool | None:
        return None

    @override
    def get_control_locked(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CONTROL_LOCK))

    @override
    async def set_control_locked(self, on: bool) -> CommandResult:
        return await self.send_attributes(
            {ATTR_CONTROL_LOCK: self.bool_to_attr_value(on)}
        )

    @override
    def get_quiet_mode(self) -> bool | None:
        return None

    @override
    async def set_quiet_mode(self, on: bool) -> CommandResult:
        LOGGER.error("Quiet mode is not supported on the HTTP API")
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_sabbath_mode(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_SABBATH_MODE))

    @override
    async def set_sabbath_mode(self, on: bool) -> CommandResult:
        return await self.send_attributes(
            {ATTR_SABBATH_MODE: self.bool_to_attr_value(on)}
        )

    @override
    def supports_quiet_mode(self) -> bool:
        return False

    @override
    def supports_control_lock(self) -> bool:
        return True

    @override
    def supports_sabbath_mode(self) -> bool:
        return True
