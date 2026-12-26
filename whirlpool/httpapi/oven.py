import logging
from typing import override

from ..cycle import POSTFIX_COOK_TIME, POSTFIX_DELAY_TIME, Cycle, cycle_attributes
from ..oven import (
    Cavity,
    CavityState,
    CleanOvenMode,
    CookMode,
    CookOperation,
    KitchenTimerOperations,
    KitchenTimerState,
)
from ..oven import (
    KitchenTimer as BaseKitchenTimer,
)
from ..oven import (
    Oven as BaseOven,
)
from ..types import CommandResult
from .appliance import Appliance
from .capabilities import OvenCapabilityProfile

LOGGER = logging.getLogger(__name__)

ATTR_DISPLAY_BRIGHTNESS = "Sys_DisplaySetBrightnessPercent"
ATTR_CONTROL_LOCK = "Sys_OperationSetControlLock"
ATTR_SABBATH_MODE = "Sys_OperationSetSabbathModeEnabled"

ATTR_POSTFIX_DOOR_OPEN_STATUS = "OpStatusDoorOpen"
ATTR_POSTFIX_DOOR_LOCKED_STATUS = "OpStatusDoorLocked"
ATTR_POSTFIX_CLEAN_OVEN_STATUS = "OpStatusCleanOven"
ATTR_POSTFIX_CLEAN_OVEN_MODE = "CycleSetCleanOvenMode"
ATTR_POSTFIX_LIGHT_STATUS = "DisplaySetLightOn"
ATTR_POSTFIX_TARGET_TEMP = "CycleSetTargetTemp"
ATTR_POSTFIX_TEMP = "DisplStatusDisplayTemp"
ATTR_POSTFIX_COOK_TIME = "TimeStatusCycleTimeElapsed"
ATTR_POSTFIX_COOK_TIME_REMAINING = "TimeStatusCookTimeRemaining"
ATTR_POSTFIX_PREHEAT_TIME_REMAINING = "TimeStatusPreheatTimeRemaining"
ATTR_POSTFIX_DELAY_TIME_REMAINING = "TimeStatusDelayTimeRemaining"
ATTR_POSTFIX_STATUS_STATE = "OpStatusState"
ATTR_POSTFIX_COOK_MODE = "CycleSetCommonMode"
ATTR_POSTFIX_MEAT_PROBE_STATUS = "AlertStatusMeatProbePluggedIn"
ATTR_POSTFIX_MEAT_PROBE_TARGET_TEMP = "CycleSetMeatProbeTargetTemp"
ATTR_POSTFIX_PREHEAT = "CycleSetPreheatOn"
ATTR_POSTFIX_SET_OPERATION = "OpSetOperations"

ATTRVAL_CAVITY_STATE_STANDBY = "0"
ATTRVAL_CAVITY_STATE_PREHEATING = "1"
ATTRVAL_CAVITY_STATE_COOKING = "2"
ATTRVAL_CAVITY_STATE_NOT_PRESENT = "4"

ATTRVAL_CAVITY_OPERATION_CANCEL = "1"
ATTRVAL_CAVITY_OPERATION_START = "2"
ATTRVAL_CAVITY_OPERATION_MODIFY = "4"
ATTRVAL_CAVITY_OPERATION_PAUSE = "5"

ATTRVAL_COOK_MODE_STANDBY = "0"
ATTRVAL_COOK_MODE_FAST_PREHEAT = "1"
ATTRVAL_COOK_MODE_BAKE = "2"
ATTRVAL_COOK_MODE_SABBATH_BAKE = "5"
ATTRVAL_COOK_MODE_CONVECT_BAKE = "6"
ATTRVAL_COOK_MODE_BROIL = "8"
ATTRVAL_COOK_MODE_CONVECT_BROIL = "9"
ATTRVAL_COOK_MODE_TRUE_CONVECT = "14"
ATTRVAL_COOK_MODE_CONVECT_ROAST = "16"
ATTRVAL_COOK_MODE_FROZEN_BAKE = "18"
ATTRVAL_COOK_MODE_FROZEN_CUSTOM = "19"
ATTRVAL_COOK_MODE_CONVENIENCE_FOOD = "20"
ATTRVAL_COOK_MODE_MULTI_RACK = "21"
ATTRVAL_COOK_MODE_SLOW_COOK = "22"
ATTRVAL_COOK_MODE_BREAD_PROOF = "23"
ATTRVAL_COOK_MODE_KEEP_WARM = "24"
ATTRVAL_COOK_MODE_ECO_FORCED_AIR = "25"
ATTRVAL_COOK_MODE_DEFROST = "26"
ATTRVAL_COOK_MODE_EXTRA_BROWNING = "27"
ATTRVAL_COOK_MODE_CLEAN_OVEN = "30"
ATTRVAL_COOK_MODE_AIR_FRY = "41"

ATTRVAL_CLEAN_OVEN_MODE_IDLE = "0"
ATTRVAL_CLEAN_OVEN_MODE_STANDARD = "1"
ATTRVAL_CLEAN_OVEN_MODE_MID = "2"
ATTRVAL_CLEAN_OVEN_MODE_EXPRESS = "5"
ATTRVAL_CLEAN_OVEN_MODE_STEAM = "7"
ATTRVAL_CLEAN_OVEN_MODE_ARE = "8"

CAVITY_PREFIX_MAP = {Cavity.Upper: "OvenUpperCavity", Cavity.Lower: "OvenLowerCavity"}

COOK_MODE_MAP = {
    CookMode.Standby: ATTRVAL_COOK_MODE_STANDBY,
    CookMode.FastPreheat: ATTRVAL_COOK_MODE_FAST_PREHEAT,
    CookMode.Bake: ATTRVAL_COOK_MODE_BAKE,
    CookMode.SabbathBake: ATTRVAL_COOK_MODE_SABBATH_BAKE,
    CookMode.ConvectBake: ATTRVAL_COOK_MODE_CONVECT_BAKE,
    CookMode.Broil: ATTRVAL_COOK_MODE_BROIL,
    CookMode.ConvectBroil: ATTRVAL_COOK_MODE_CONVECT_BROIL,
    CookMode.TrueConvect: ATTRVAL_COOK_MODE_TRUE_CONVECT,
    CookMode.ConvectRoast: ATTRVAL_COOK_MODE_CONVECT_ROAST,
    CookMode.FrozenBake: ATTRVAL_COOK_MODE_FROZEN_BAKE,
    CookMode.FrozenCustom: ATTRVAL_COOK_MODE_FROZEN_CUSTOM,
    CookMode.ConvenienceFood: ATTRVAL_COOK_MODE_CONVENIENCE_FOOD,
    CookMode.MultiRack: ATTRVAL_COOK_MODE_MULTI_RACK,
    CookMode.SlowCook: ATTRVAL_COOK_MODE_SLOW_COOK,
    CookMode.BreadProof: ATTRVAL_COOK_MODE_BREAD_PROOF,
    CookMode.KeepWarm: ATTRVAL_COOK_MODE_KEEP_WARM,
    CookMode.EcoForcedAir: ATTRVAL_COOK_MODE_ECO_FORCED_AIR,
    CookMode.Defrost: ATTRVAL_COOK_MODE_DEFROST,
    CookMode.ExtraBrowning: ATTRVAL_COOK_MODE_EXTRA_BROWNING,
    CookMode.CleanOven: ATTRVAL_COOK_MODE_CLEAN_OVEN,
    CookMode.AirFry: ATTRVAL_COOK_MODE_AIR_FRY,
}

CLEAN_OVEN_MODE_MAP = {
    CleanOvenMode.Idle: ATTRVAL_CLEAN_OVEN_MODE_IDLE,
    CleanOvenMode.Standard: ATTRVAL_CLEAN_OVEN_MODE_STANDARD,
    CleanOvenMode.Mid: ATTRVAL_CLEAN_OVEN_MODE_MID,
    CleanOvenMode.Express: ATTRVAL_CLEAN_OVEN_MODE_EXPRESS,
    CleanOvenMode.Steam: ATTRVAL_CLEAN_OVEN_MODE_STEAM,
    CleanOvenMode.Are: ATTRVAL_CLEAN_OVEN_MODE_ARE,
}

COOK_OPERATION_MAP = {
    CookOperation.Cancel: ATTRVAL_CAVITY_OPERATION_CANCEL,
    CookOperation.Start: ATTRVAL_CAVITY_OPERATION_START,
    CookOperation.Modify: ATTRVAL_CAVITY_OPERATION_MODIFY,
    CookOperation.Pause: ATTRVAL_CAVITY_OPERATION_PAUSE,
}

CAVITY_STATE_MAP = {
    CavityState.Standby: ATTRVAL_CAVITY_STATE_STANDBY,
    CavityState.Preheating: ATTRVAL_CAVITY_STATE_PREHEATING,
    CavityState.Cooking: ATTRVAL_CAVITY_STATE_COOKING,
    CavityState.NotPresent: ATTRVAL_CAVITY_STATE_NOT_PRESENT,
}

ATTR_POSTFIX_KITCHEN_TIMER_TIME_REMAINING = "StatusTimeRemaining"
ATTR_POSTFIX_KITCHEN_TIMER_STATUS = "StatusState"
ATTR_POSTFIX_KITCHEN_TIMER_SET_TIME = "SetTimeSet"
ATTR_POSTFIX_KITCHEN_TIMER_SET_OPS = "SetOperations"

ATTRVAL_KITCHEN_TIMER_STATE_STANDBY = "0"
ATTRVAL_KITCHEN_TIMER_STATE_RUNNING = "1"
ATTRVAL_KITCHEN_TIMER_STATE_COMPLETED = "3"

ATTRVAL_KITCHEN_TIMER_OPERATION_CANCEL = "1"
ATTRVAL_KITCHEN_TIMER_OPERATION_START = "2"

KITCHEN_TIMER_STATE_MAP = {
    KitchenTimerState.Standby: ATTRVAL_KITCHEN_TIMER_STATE_STANDBY,
    KitchenTimerState.Running: ATTRVAL_KITCHEN_TIMER_STATE_RUNNING,
    KitchenTimerState.Completed: ATTRVAL_KITCHEN_TIMER_STATE_COMPLETED,
}

KITCHEN_TIMER_OPERATIONS_MAP = {
    KitchenTimerOperations.Cancel: ATTRVAL_KITCHEN_TIMER_OPERATION_CANCEL,
    KitchenTimerOperations.Start: ATTRVAL_KITCHEN_TIMER_OPERATION_START,
}


class KitchenTimer(BaseKitchenTimer):
    def __init__(self, appliance: Appliance, timer_id: int = 1):
        self._timer_id = timer_id
        self._appliance = appliance
        self._attr_prefix = f"KitchenTimer{timer_id:02d}_"

    def get_total_time(self) -> int | None:
        return self._appliance._get_int_attribute(
            self._attr_prefix + ATTR_POSTFIX_KITCHEN_TIMER_SET_TIME
        )

    def get_remaining_time(self) -> int | None:
        return self._appliance._get_int_attribute(
            self._attr_prefix + ATTR_POSTFIX_KITCHEN_TIMER_TIME_REMAINING
        )

    def get_state(self) -> KitchenTimerState | None:
        state_raw = self._appliance._get_attribute(
            self._attr_prefix + ATTR_POSTFIX_KITCHEN_TIMER_STATUS
        )
        for k, v in KITCHEN_TIMER_STATE_MAP.items():
            if v == state_raw:
                return k
        LOGGER.error("Unknown kitchen timer state: %s", state_raw)
        return None

    async def set_timer(
        self,
        timer_time: int,
        operation: KitchenTimerOperations = KitchenTimerOperations.Start,
    ) -> CommandResult:
        return await self._appliance.send_attributes(
            {
                self._attr_prefix + ATTR_POSTFIX_KITCHEN_TIMER_SET_TIME: str(
                    timer_time
                ),
                self._attr_prefix
                + ATTR_POSTFIX_KITCHEN_TIMER_SET_OPS: KITCHEN_TIMER_OPERATIONS_MAP[
                    operation
                ],
            }
        )

    async def cancel_timer(self) -> CommandResult:
        return await self._appliance.send_attributes(
            {
                self._attr_prefix
                + ATTR_POSTFIX_KITCHEN_TIMER_SET_OPS: KITCHEN_TIMER_OPERATIONS_MAP[
                    KitchenTimerOperations.Cancel
                ]
            }
        )


class Oven(BaseOven, Appliance[OvenCapabilityProfile]):
    @override
    def get_supported_cook_modes(
        self, cavity: Cavity = Cavity.Upper
    ) -> set[CookMode] | None:
        if self.capability_profile is None:
            return None
        modes = self.capability_profile.cook_modes.get(cavity)
        return None if modes is None else set(modes)

    @override
    def get_cycles(self, cavity: Cavity = Cavity.Upper) -> tuple[Cycle, ...] | None:
        if self.capability_profile is None:
            return None
        return self.capability_profile.cycles.get(cavity)

    @override
    def get_cycle(self, cavity: Cavity = Cavity.Upper) -> Cycle | None:
        return next(
            (c for c in self.get_cycles(cavity) or () if self._is_selected(c)), None
        )

    def _is_selected(self, cycle: Cycle) -> bool:
        return all(
            self._get_attribute(attribute) == value
            for attribute, value in cycle.attributes.items()
        )

    def _get_current_values(self, cycle: Cycle, cavity: Cavity) -> dict[str, str]:
        """The raw values of the running cycle's parameters, by attribute."""
        prefix = CAVITY_PREFIX_MAP[cavity] + "_"
        # The oven counts down from the times it is sent, so the current value
        # of a time is what is left of it. The cook time only counts down once
        # the oven is cooking.
        sources = {
            prefix + POSTFIX_DELAY_TIME: prefix + ATTR_POSTFIX_DELAY_TIME_REMAINING
        }
        if self.get_cavity_state(cavity) == CavityState.Cooking:
            sources[prefix + POSTFIX_COOK_TIME] = (
                prefix + ATTR_POSTFIX_COOK_TIME_REMAINING
            )
        values = {
            attribute: self._get_attribute(sources.get(attribute, attribute))
            for attribute in cycle.parameters
        }
        # The oven reports "0" for a value that isn't set
        return {
            attribute: value
            for attribute, value in values.items()
            if value is not None and value != "0"
        }

    @override
    async def start_cycle(
        self,
        cycle: Cycle | str,
        cavity: Cavity = Cavity.Upper,
        *,
        duration_seconds: int | None = None,
        target_temp: float | None = None,
        preheat: bool | None = None,
        broil_level: str | None = None,
        operation_type: CookOperation = CookOperation.Start,
    ) -> CommandResult:
        if isinstance(cycle, str):
            found = next(
                (c for c in self.get_cycles(cavity) or () if cycle in (c.key, c.name)),
                None,
            )
            if found is None:
                raise ValueError(f"Unknown cycle {cycle!r}")
            cycle = found
        current = None
        if operation_type == CookOperation.Modify and self._is_selected(cycle):
            # The oven resets the values a modify leaves out
            current = self._get_current_values(cycle, cavity)
        cavity_prefix = CAVITY_PREFIX_MAP[cavity] + "_"
        attrs = cycle_attributes(
            cycle,
            cavity_prefix,
            duration_seconds=duration_seconds,
            target_temp=target_temp,
            preheat=preheat,
            broil_level=broil_level,
            current=current,
        )
        # Must come last: the oven applies the values above on the operation
        attrs[cavity_prefix + ATTR_POSTFIX_SET_OPERATION] = COOK_OPERATION_MAP[
            operation_type
        ]
        return await self.send_attributes(attrs)

    @override
    def get_meat_probe_status(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return self.attr_value_to_bool(
            self._get_attribute(
                CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_MEAT_PROBE_STATUS
            )
        )

    @override
    def get_door_opened(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return self.attr_value_to_bool(
            self._get_attribute(
                CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_DOOR_OPEN_STATUS
            )
        )

    @override
    def get_door_locked(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return self.attr_value_to_bool(
            self._get_attribute(
                CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_DOOR_LOCKED_STATUS
            )
        )

    @override
    def get_clean_oven_status(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return self.attr_value_to_bool(
            self._get_attribute(
                CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_CLEAN_OVEN_STATUS
            )
        )

    @override
    def get_clean_oven_mode(
        self, cavity: Cavity = Cavity.Upper
    ) -> CleanOvenMode | None:
        mode_raw = self._get_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_CLEAN_OVEN_MODE
        )
        if mode_raw is None:
            LOGGER.debug("Clean oven mode attribute missing for cavity %s", cavity)
            return None
        for k, v in CLEAN_OVEN_MODE_MAP.items():
            if v == mode_raw:
                return k
        LOGGER.error("Unknown clean oven mode: %s", mode_raw)
        return None

    @override
    def get_display_brightness_percent(self) -> int | None:
        brightness = self._get_attribute(ATTR_DISPLAY_BRIGHTNESS)
        return int(brightness) if brightness is not None else None

    @override
    async def set_display_brightness_percent(self, pct: int) -> CommandResult:
        return await self.send_attributes({ATTR_DISPLAY_BRIGHTNESS: str(pct)})

    @override
    def get_cook_time(self, cavity: Cavity = Cavity.Upper) -> int | None:
        time = self._get_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_COOK_TIME
        )
        return int(time) if time is not None else None

    @override
    def get_cook_time_remaining(self, cavity: Cavity = Cavity.Upper) -> int | None:
        return self._get_int_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_COOK_TIME_REMAINING
        )

    @override
    def get_preheat_time_remaining(self, cavity: Cavity = Cavity.Upper) -> int | None:
        return self._get_int_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_PREHEAT_TIME_REMAINING
        )

    @override
    def get_control_locked(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CONTROL_LOCK))

    @override
    async def set_control_locked(self, on: bool) -> CommandResult:
        return await self.send_attributes(
            {ATTR_CONTROL_LOCK: self.bool_to_attr_value(on)}
        )

    @override
    def get_light(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return self.attr_value_to_bool(
            self._get_attribute(
                CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_LIGHT_STATUS
            )
        )

    @override
    async def set_light(self, on: bool, cavity: Cavity = Cavity.Upper) -> CommandResult:
        return await self.send_attributes(
            {
                CAVITY_PREFIX_MAP[cavity]
                + "_"
                + ATTR_POSTFIX_LIGHT_STATUS: self.bool_to_attr_value(on)
            }
        )

    @override
    def get_temp(self, cavity: Cavity = Cavity.Upper) -> float | None:
        reported_temp = self._get_int_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_TEMP
        )
        if reported_temp is None or reported_temp == 0:
            return None

        # temperatures are returned in 1/10ths of a degree Celsius,
        # e.g. 2600 returned = 260C
        return reported_temp / 10

    @override
    def get_target_temp(self, cavity: Cavity = Cavity.Upper) -> float | None:
        reported_temp = self._get_int_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_TARGET_TEMP
        )
        if reported_temp is None or reported_temp == 0:
            return None

        # temperatures are returned in 1/10ths of a degree Celsius,
        # e.g. 2600 returned = 260C
        return reported_temp / 10

    @override
    def get_preheat(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return self.attr_value_to_bool(
            self._get_attribute(CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_PREHEAT)
        )

    @override
    def get_cavity_state(self, cavity: Cavity = Cavity.Upper) -> CavityState | None:
        state_raw = self._get_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_STATUS_STATE
        )
        if state_raw is None:
            # The attribute can be asbsent when the oven is offline
            LOGGER.debug("Cavity state attribute missing for cavity %s", cavity)
            return None
        for k, v in CAVITY_STATE_MAP.items():
            if v == state_raw:
                return k
        LOGGER.error("Unknown cavity state: %s", state_raw)
        return None

    @override
    def get_oven_cavity_exists(self, cavity: Cavity) -> bool:
        profile = self.capability_profile
        if profile is not None and profile.cavities:
            return cavity in profile.cavities
        # Fallback to checking the cavity state: it is usually absent in single-cavity
        # ovens (but not always)
        cavity_state = self.get_cavity_state(cavity=cavity)
        return cavity_state is not None and cavity_state != CavityState.NotPresent

    @override
    def get_kitchen_timer(self, timer_id: int = 1) -> KitchenTimer:
        timer = KitchenTimer(appliance=self, timer_id=timer_id)
        return timer

    @override
    def get_cook_mode(self, cavity: Cavity = Cavity.Upper) -> CookMode | None:
        cook_mode_raw = self._get_attribute(
            CAVITY_PREFIX_MAP[cavity] + "_" + ATTR_POSTFIX_COOK_MODE
        )
        for k, v in COOK_MODE_MAP.items():
            if v == cook_mode_raw:
                return k
        LOGGER.error("Unknown cook mode: %s", cook_mode_raw)
        return None

    @override
    async def set_cook(
        self,
        target_temp: float,
        mode: CookMode = CookMode.Bake,
        cavity: Cavity = Cavity.Upper,
        rapid_preheat: bool | None = None,
        meat_probe_target_temp: float | None = None,
        delay_cook: int | None = None,
        operation_type: CookOperation = CookOperation.Start,
        preheat: bool | None = None,
    ) -> CommandResult:
        cavity_prefix = CAVITY_PREFIX_MAP[cavity] + "_"
        attrs: dict[str, str] = {
            cavity_prefix + ATTR_POSTFIX_COOK_MODE: COOK_MODE_MAP[mode],
            cavity_prefix + ATTR_POSTFIX_TARGET_TEMP: str(round(target_temp * 10)),
        }
        if preheat is not None:
            # Must come before the operation: the oven ignores it otherwise
            attrs[cavity_prefix + ATTR_POSTFIX_PREHEAT] = self.bool_to_attr_value(
                preheat
            )
        attrs[cavity_prefix + ATTR_POSTFIX_SET_OPERATION] = COOK_OPERATION_MAP[
            operation_type
        ]
        if meat_probe_target_temp is not None:
            attrs[cavity_prefix + ATTR_POSTFIX_MEAT_PROBE_TARGET_TEMP] = str(
                round(meat_probe_target_temp * 10)
            )

        return await self.send_attributes(attrs)

    @override
    async def stop_cook(self, cavity: Cavity = Cavity.Upper) -> CommandResult:
        return await self.send_attributes(
            {
                CAVITY_PREFIX_MAP[cavity]
                + "_"
                + ATTR_POSTFIX_SET_OPERATION: COOK_OPERATION_MAP[CookOperation.Cancel]
            }
        )

    @override
    def get_sabbath_mode(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_SABBATH_MODE))

    @override
    async def set_sabbath_mode(self, on: bool) -> CommandResult:
        return await self.send_attributes(
            {ATTR_SABBATH_MODE: self.bool_to_attr_value(on)}
        )
