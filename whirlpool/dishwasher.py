from abc import ABC, abstractmethod
from enum import Enum

from .appliance import Appliance


class MachineState(Enum):
    """Machine states observed for JennAir JDTSS246GS0, not a complete enum."""

    Standby = 1
    Setting = 2
    RunningMainCycle = 3
    Starting = 4  # Observed as a brief start transition, about two seconds.
    Delay = 5
    DoorOpen = 6
    Complete = 7


class CycleState(Enum):
    """Observed dishwasher cycle phases; some labels are tentative."""

    NotActive = 0
    Phase1 = 1  # Mid-cycle phase, exact role unknown.
    Phase2 = 2  # Observed in a prior running sample, exact role unknown.
    MainWash = 3
    Prewash = 4
    Rinse = 5
    Drying = 6  # Final phase in this capture.


class Dishwasher(Appliance, ABC):
    """Base interface for dishwashers.

    HTTP attribute mappings are based on full-cycle observations from one
    JennAir JDTSS246GS0. Other models may expose different attributes or state
    values.
    """

    @abstractmethod
    def get_machine_state(self) -> MachineState | None:
        pass

    @abstractmethod
    def get_door_open(self) -> bool | None:
        pass

    @abstractmethod
    def get_time_remaining(self) -> int | None:
        pass

    @abstractmethod
    def get_cycle_state(self) -> CycleState | None:
        pass

    @abstractmethod
    def get_cycle_clean(self) -> bool | None:
        pass

    @abstractmethod
    def get_delay_time(self) -> int | None:
        pass
