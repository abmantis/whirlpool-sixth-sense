import logging
from typing import override

from ..dishwasher import CycleState, MachineState
from ..dishwasher import Dishwasher as BaseDishwasher
from .appliance import Appliance

ATTR_MACHINE_STATE = "Cavity_OperationStatusMachineState"
ATTR_DOOR_OPEN = "Cavity_OperationStatusDoorOpen"
ATTR_TIME_REMAINING = "Cavity_TimeStatusEstTimeRemaining"
ATTR_CYCLE_STATE = "Cavity_CycleStatusCycleState"
ATTR_CYCLE_CLEAN = "Cavity_CycleStatusCycleClean"
ATTR_DELAY_TIME = "Cavity_TimeSetDelayTime"

LOGGER = logging.getLogger(__name__)
_LOGGED_UNMAPPED_STATES: set[tuple[str, str]] = set()
_LOGGED_UNMAPPED_CYCLE_STATES: set[tuple[str, str]] = set()


def _log_unmapped_once(
    logged_states: set[tuple[str, str]],
    state_raw: str,
    said: str,
    message: str,
) -> None:
    """Log an unrecognized raw state only once per appliance and code."""
    key = (said, state_raw)
    if key not in logged_states:
        logged_states.add(key)
        if LOGGER.isEnabledFor(logging.DEBUG):
            LOGGER.debug(message, state_raw, said)


MACHINE_STATE_MAP = {
    "1": MachineState.Standby,
    "2": MachineState.Setting,
    "3": MachineState.RunningMainCycle,
    "4": MachineState.Starting,
    "5": MachineState.Delay,
    "6": MachineState.DoorOpen,
    "7": MachineState.Complete,
}

CYCLE_STATE_MAP = {
    "0": CycleState.NotActive,
    "3": CycleState.MainWash,
    "4": CycleState.Prewash,
    "5": CycleState.Rinse,
    "6": CycleState.Drying,
}


class Dishwasher(BaseDishwasher, Appliance):
    """HTTP API support based on full-cycle JennAir JDTSS246GS0 observations."""

    @override
    def get_machine_state(self) -> MachineState | None:
        if (state_raw := self._get_attribute(ATTR_MACHINE_STATE)) is None:
            return None
        state = MACHINE_STATE_MAP.get(state_raw)
        if state is None:
            # Keep unobserved codes unmapped, but make new device samples discoverable.
            _log_unmapped_once(
                _LOGGED_UNMAPPED_STATES,
                state_raw,
                self.said,
                "Unmapped dishwasher machine state %s for %s",
            )
        return state

    @override
    def get_door_open(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_DOOR_OPEN))

    @override
    def get_time_remaining(self) -> int | None:
        return self._get_int_attribute(ATTR_TIME_REMAINING)

    @override
    def get_cycle_state(self) -> CycleState | None:
        state_raw = self._get_attribute(ATTR_CYCLE_STATE)
        if state_raw is None:
            return None
        state = CYCLE_STATE_MAP.get(state_raw)
        if state is None:
            _log_unmapped_once(
                _LOGGED_UNMAPPED_CYCLE_STATES,
                state_raw,
                self.said,
                "Unmapped dishwasher cycle state %s for %s",
            )
        return state

    @override
    def get_cycle_clean(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(ATTR_CYCLE_CLEAN))

    @override
    def get_delay_time(self) -> int | None:
        return self._get_int_attribute(ATTR_DELAY_TIME)
