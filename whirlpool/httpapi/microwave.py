"""Microwave on the HTTP (legacy) API."""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import override

from ..microwave import (
    HoodFanSpeed,
    HoodLightColor,
    HoodLightLevel,
    MicrowaveCavityState,
    MicrowaveDoorStatus,
    Recipe,
)
from ..microwave import (
    Microwave as BaseMicrowave,
)
from .appliance import Appliance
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
ATTR_TARGET_TEMP = ATTR_PREFIX + "CycleSetTargetTemp"
ATTR_PREHEAT = ATTR_PREFIX + "CycleSetPreheatOn"
ATTR_BROIL_LEVEL = ATTR_PREFIX + "CycleSetBroilLevel"
ATTR_DELAY_TIME_SET = ATTR_PREFIX + "TimeSetDelayTime"
ATTR_DELAY_TIME_REMAINING = ATTR_PREFIX + "TimeStatusDelayTimeRemaining"

ATTRVAL_STATE_IDLE = "0"
ATTRVAL_STATE_STARTING = "1"  # starting / preheating
ATTRVAL_STATE_PROGRAMMING = "2"  # cycle being set up, a few seconds before start
ATTRVAL_STATE_COOKING = "4"
# Door open, with or without a cycle in progress: see get_cavity_state()
ATTRVAL_STATE_DOOR_OPEN = "7"
# Waiting for the user, e.g. preheat target reached
ATTRVAL_STATE_WAITING = "8"
# Cycle started with a delay, waiting for its start time
ATTRVAL_STATE_DELAYED_START = "12"
ATTRVAL_STATE_COMPLETED = "13"  # shown for a few seconds at the end of a cycle
ATTRVAL_OPERATION_CANCEL = "1"  # same code as the HTTP oven cavity
ATTRVAL_OPERATION_START = "2"  # same code as the HTTP oven cavity

CAVITY_STATE_MAP = {
    ATTRVAL_STATE_IDLE: MicrowaveCavityState.Idle,
    ATTRVAL_STATE_STARTING: MicrowaveCavityState.Cooking,
    ATTRVAL_STATE_PROGRAMMING: MicrowaveCavityState.Idle,
    ATTRVAL_STATE_COOKING: MicrowaveCavityState.Cooking,
    ATTRVAL_STATE_WAITING: MicrowaveCavityState.Paused,
    ATTRVAL_STATE_COMPLETED: MicrowaveCavityState.Completed,
}

# Cook timer states that mean a cycle is in progress. With the door open (state 7)
# the cook timer tells a paused cycle from an idle microwave. "1" (running) is
# included because the timer can lag behind the door opening.
COOK_TIMER_IN_CYCLE = {"1", "2"}

COOK_TIMER_STATE_MAP = {
    "0": "idle",
    "1": "running",
    "2": "paused",
    "3": "completed",
}

# "1" is not mapped: it looks like a panel preference, values stay in Celsius
TEMP_UNITS_MAP = {"0": "C"}


class MicrowaveProgram(Enum):
    """Manual cooking programs of the W9 built-in microwaves (HTTP API)."""

    Microwave = "microwave"
    Crisp = "crisp"
    ConvectBake = "convect_bake"
    ConvectBakeMicrowave = "convect_bake_microwave"
    Grill = "grill"
    GrillMicrowave = "grill_microwave"
    TurboGrill = "turbo_grill"
    TurboGrillMicrowave = "turbo_grill_microwave"
    RapidPreheat = "rapid_preheat"
    KeepWarm = "keep_warm"
    BreadProof = "bread_proof"


MICROWAVE_POWER_WATTS = (90, 160, 350, 500, 650, 800, 1000)

# The grill programs always report broil level 5 ("high"); the app offers no other
GRILL_BROIL_LEVEL = "5"


@dataclass(frozen=True)
class ProgramSpec:
    """How a manual program is started, captured from the official app."""

    # Attribute and value selecting the program
    mode_attribute: str
    mode_value: str
    # Allowed microwave power in watts; empty if the program has no microwave
    power_watts: tuple[int, ...] = ()
    # Allowed target temperature in degrees Celsius, in steps of 5
    temp_range: tuple[int, int] | None = None
    # Temperature the program always uses, sent as its target
    fixed_temp: int | None = None
    # Whether preheat can be chosen, and its value when it cannot
    preheat_selectable: bool = False
    preheat_fixed: bool | None = None
    grill: bool = False
    delay_allowed: bool = False
    # Whether a cook time is required (always for microwave programs)
    duration_required: bool = False
    # Whether a cook time can be set at all
    duration_allowed: bool = True


TEMP_STEP = 5

PROGRAM_SPECS: dict[MicrowaveProgram, ProgramSpec] = {
    MicrowaveProgram.Microwave: ProgramSpec(
        ATTR_PREFIX + "ModeSetCook",
        "1",
        power_watts=MICROWAVE_POWER_WATTS,
        duration_required=True,
    ),
    MicrowaveProgram.Crisp: ProgramSpec(
        ATTR_PREFIX + "ModeSetBrowningPan", "1", duration_required=True
    ),
    MicrowaveProgram.ConvectBake: ProgramSpec(
        ATTR_PREFIX + "ModeSetRegularConvectBake",
        "1",
        temp_range=(30, 225),
        preheat_selectable=True,
    ),
    MicrowaveProgram.ConvectBakeMicrowave: ProgramSpec(
        ATTR_PREFIX + "ModeSetRegularConvectBakeAndMw",
        "1",
        power_watts=(90, 160, 350),
        temp_range=(50, 200),
        duration_required=True,
    ),
    MicrowaveProgram.Grill: ProgramSpec(
        ATTR_PREFIX + "ModeSetBroilAndGrill", "1", grill=True, delay_allowed=True
    ),
    MicrowaveProgram.GrillMicrowave: ProgramSpec(
        ATTR_PREFIX + "ModeSetBroilAndGrill",
        "4",
        power_watts=(90, 160, 350, 500, 650),
        grill=True,
        duration_required=True,
    ),
    MicrowaveProgram.TurboGrill: ProgramSpec(
        ATTR_PREFIX + "ModeSetBroilAndGrill", "5", grill=True, delay_allowed=True
    ),
    MicrowaveProgram.TurboGrillMicrowave: ProgramSpec(
        ATTR_PREFIX + "ModeSetBroilAndGrill",
        "6",
        power_watts=(90, 160, 350, 500, 650),
        grill=True,
        duration_required=True,
    ),
    MicrowaveProgram.RapidPreheat: ProgramSpec(
        ATTR_PREFIX + "ModeSetConvectBake",
        "20",
        temp_range=(50, 225),
        preheat_fixed=True,
        duration_allowed=False,
    ),
    MicrowaveProgram.KeepWarm: ProgramSpec(
        ATTR_PREFIX + "ModeSetKeepWarm", "1", fixed_temp=65
    ),
    MicrowaveProgram.BreadProof: ProgramSpec(
        ATTR_PREFIX + "CycleSetBreadProof", "1", fixed_temp=40
    ),
}


class Microwave(BaseMicrowave, Appliance):
    @override
    def get_cavity_state(self) -> MicrowaveCavityState | None:
        state_raw = self._get_attribute(ATTR_STATUS_STATE)
        if state_raw is None:
            return None
        if state_raw == ATTRVAL_STATE_DOOR_OPEN:
            in_cycle = self._get_attribute(ATTR_COOK_TIME_STATE) in COOK_TIMER_IN_CYCLE
            return (
                MicrowaveCavityState.Paused if in_cycle else MicrowaveCavityState.Idle
            )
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
    async def set_cavity_light(self, on: bool) -> bool:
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
    ) -> bool:
        LOGGER.error("Starting a cook cycle is not supported on the HTTP API")
        return False

    @override
    async def stop_cook(self) -> bool:
        return await self.send_attributes(
            {ATTR_SET_OPERATIONS: ATTRVAL_OPERATION_CANCEL}
        )

    # TODO: add to parent
    async def start_program(
        self,
        program: MicrowaveProgram,
        duration_seconds: int = 0,
        power_watts: int | None = None,
        target_temp: int | None = None,
        preheat: bool | None = None,
        delay_seconds: int = 0,
    ) -> bool:
        """Start one of the manual programs, as the official app does.

        target_temp is in degrees Celsius. duration_seconds 0 means no cook
        time, where the program allows it. Raises ValueError for a parameter
        the program does not take or a value outside its range.
        """
        spec = PROGRAM_SPECS[program]
        name = program.value
        attrs: dict[str, str] = {spec.mode_attribute: spec.mode_value}

        if spec.power_watts:
            if power_watts not in spec.power_watts:
                raise ValueError(
                    f"power_watts must be one of {spec.power_watts} for {name!r}"
                )
            attrs[ATTR_COOK_POWER_WATTS] = str(power_watts)
        elif power_watts is not None:
            raise ValueError(f"{name!r} does not take power_watts")

        if spec.temp_range is not None:
            low, high = spec.temp_range
            if (
                target_temp is None
                or not low <= target_temp <= high
                or target_temp % TEMP_STEP
            ):
                raise ValueError(
                    f"target_temp must be {low}-{high} in steps of {TEMP_STEP} "
                    f"for {name!r}"
                )
            attrs[ATTR_TARGET_TEMP] = str(target_temp * 10)
        elif target_temp is not None:
            raise ValueError(f"{name!r} does not take target_temp")
        elif spec.fixed_temp is not None:
            attrs[ATTR_TARGET_TEMP] = str(spec.fixed_temp * 10)

        if spec.preheat_selectable:
            if preheat is not None:
                attrs[ATTR_PREHEAT] = self.bool_to_attr_value(preheat)
        elif preheat is not None:
            raise ValueError(f"{name!r} does not take preheat")
        elif spec.preheat_fixed is not None:
            attrs[ATTR_PREHEAT] = self.bool_to_attr_value(spec.preheat_fixed)

        if spec.grill:
            attrs[ATTR_BROIL_LEVEL] = GRILL_BROIL_LEVEL

        if duration_seconds < 0:
            raise ValueError("duration_seconds must not be negative")
        if spec.duration_required and duration_seconds == 0:
            raise ValueError(f"{name!r} needs a duration_seconds")
        if not spec.duration_allowed and duration_seconds:
            raise ValueError(f"{name!r} does not take duration_seconds")
        if duration_seconds:
            attrs[ATTR_COOK_TIME_SET] = str(duration_seconds)

        if delay_seconds < 0:
            raise ValueError("delay_seconds must not be negative")
        if delay_seconds and not spec.delay_allowed:
            raise ValueError(f"{name!r} does not take delay_seconds")
        if delay_seconds:
            attrs[ATTR_DELAY_TIME_SET] = str(delay_seconds)

        # Must come last, as on the oven: the start applies the values above
        attrs[ATTR_SET_OPERATIONS] = ATTRVAL_OPERATION_START
        return await self.send_attributes(attrs)

    # TODO: add to parent
    def get_preheating(self) -> bool | None:
        """Whether the cavity is preheating to the program's temperature."""
        state_raw = self._get_attribute(ATTR_STATUS_STATE)
        if state_raw is None:
            return None
        return state_raw == ATTRVAL_STATE_STARTING

    # TODO: add to parent
    def get_preheat_reached(self) -> bool | None:
        """Whether the preheat temperature is reached, waiting for the user."""
        state_raw = self._get_attribute(ATTR_STATUS_STATE)
        if state_raw is None:
            return None
        return state_raw == ATTRVAL_STATE_WAITING

    # TODO: add to parent
    def get_delayed_start(self) -> bool | None:
        """Whether a cycle is waiting for its delayed start time."""
        state_raw = self._get_attribute(ATTR_STATUS_STATE)
        if state_raw is None:
            return None
        return state_raw == ATTRVAL_STATE_DELAYED_START

    # TODO: add to parent
    def get_delay_time_remaining(self) -> int | None:
        return self._get_int_attribute(ATTR_DELAY_TIME_REMAINING)

    @override
    def get_mwo_power_level(self) -> int | None:
        # The HTTP API reports the power in watts, not as a percentage
        return None

    # TODO: add to parent
    def get_cook_power_watts(self) -> int | None:
        return self._get_int_attribute(ATTR_COOK_POWER_WATTS)

    @override
    def get_cook_timer_state(self) -> str | None:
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

    # TODO: add to parent
    def get_cook_time_remaining(self) -> int | None:
        return self._get_int_attribute(ATTR_COOK_TIME_REMAINING)

    # TODO: add to parent
    def get_cook_time_elapsed(self) -> int | None:
        return self._get_int_attribute(ATTR_COOK_TIME_ELAPSED)

    # TODO: add to parent
    def get_cycle_count(self) -> int | None:
        return self._get_int_attribute(ATTR_ODOMETER)

    # TODO: add to parent
    def get_kitchen_timer(self, timer_id: int = 1) -> KitchenTimer:
        return KitchenTimer(appliance=self, timer_id=timer_id)

    @override
    def get_hood_light_level(self) -> HoodLightLevel | None:
        return None

    @override
    async def set_hood_light_level(self, level: HoodLightLevel) -> bool:
        LOGGER.error("Hood light is not supported on the HTTP API")
        return False

    @override
    def get_hood_light_color(self) -> HoodLightColor | None:
        return None

    @override
    async def set_hood_light_color(self, color: HoodLightColor) -> bool:
        LOGGER.error("Hood light color is not supported on the HTTP API")
        return False

    @override
    def get_hood_fan_speed(self) -> HoodFanSpeed | None:
        return None

    @override
    async def set_hood_fan_speed(self, speed: HoodFanSpeed) -> bool:
        LOGGER.error("Hood fan is not supported on the HTTP API")
        return False

    @override
    def get_remote_start_enabled(self) -> bool | None:
        return None

    @override
    def get_control_locked(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CONTROL_LOCK))

    @override
    async def set_control_locked(self, on: bool) -> bool:
        return await self.send_attributes(
            {ATTR_CONTROL_LOCK: self.bool_to_attr_value(on)}
        )

    @override
    def get_quiet_mode(self) -> bool | None:
        return None

    @override
    async def set_quiet_mode(self, on: bool) -> bool:
        LOGGER.error("Quiet mode is not supported on the HTTP API")
        return False

    @override
    def get_sabbath_mode(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_SABBATH_MODE))

    @override
    async def set_sabbath_mode(self, on: bool) -> bool:
        return await self.send_attributes(
            {ATTR_SABBATH_MODE: self.bool_to_attr_value(on)}
        )

    @override
    def supports_hood_fan(self) -> bool:
        return False

    @override
    def supports_hood_light_level(self) -> bool:
        return False

    @override
    def supports_hood_light_color(self) -> bool:
        return False

    @override
    def supports_quiet_mode(self) -> bool:
        return False

    @override
    def supports_control_lock(self) -> bool:
        return True

    @override
    def supports_sabbath_mode(self) -> bool:
        return True
