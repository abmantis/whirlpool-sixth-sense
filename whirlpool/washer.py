from abc import ABC, abstractmethod
from collections.abc import Mapping
from enum import Enum

from .appliance import Appliance


class MachineState(Enum):
    Standby = 0
    Setting = 1
    DelayCountdownMode = 2
    DelayPause = 3
    SmartDelay = 4
    SmartGridPause = 5
    Pause = 6
    RunningMainCycle = 7
    RunningPostCycle = 8
    Exceptions = 9
    Complete = 10
    PowerFailure = 11
    ServiceDiagnostic = 12
    FactoryDiagnostic = 13
    LifeTest = 14
    CustomerFocusMode = 15
    DemoMode = 16
    HardStopOrError = 17
    SystemInit = 18


class CycleOption(Enum):
    SoilLevel = 0
    WashTemperature = 1
    SpinSpeed = 2
    ExtraRinse = 3
    PreSoak = 4
    PostCare = 5
    Steam = 6
    WaterLevel = 7
    Dispenser = 8
    Pets = 9
    ExtraPower = 10


class Washer(Appliance, ABC):
    @abstractmethod
    def get_machine_state(self) -> MachineState | None:
        pass

    @abstractmethod
    def get_cycle_status_sensing(self) -> bool | None:
        pass

    @abstractmethod
    def get_cycle_status_filling(self) -> bool | None:
        pass

    @abstractmethod
    def get_cycle_status_soaking(self) -> bool | None:
        pass

    @abstractmethod
    def get_cycle_status_washing(self) -> bool | None:
        pass

    @abstractmethod
    def get_cycle_status_rinsing(self) -> bool | None:
        pass

    @abstractmethod
    def get_cycle_status_spinning(self) -> bool | None:
        pass

    @abstractmethod
    def get_dispense_1_level(self) -> int | None:
        pass

    def supports_dispense_level(self) -> bool:
        """Return whether ``get_dispense_1_level()`` is implemented.

        When this is ``False``, ``get_dispense_1_level()`` raises
        ``NotImplementedError``, so callers can skip the dispense level.
        """
        return True

    @abstractmethod
    def get_door_open(self) -> bool | None:
        pass

    @abstractmethod
    def get_time_remaining(self) -> int | None:
        pass

    def get_cycle_time_complete(self) -> int | None:
        """Return the Unix time (s) at which the running cycle is predicted to end.

        ``None`` when no cycle is running or the backend does not report it.
        """
        return None

    def supports_cycle_control(self) -> bool:
        """Return whether start_cycle() and cancel_cycle() are implemented."""
        return False

    def get_supported_cycles(self) -> list[str]:
        """Cycle names start_cycle() accepts, in the appliance's order."""
        return []

    def get_cycle_name(self) -> str | None:
        """The cycle currently selected on the appliance."""
        return None

    def get_remote_start_enabled(self) -> bool | None:
        """Whether Remote Start is enabled on the appliance panel."""
        return None

    def get_delay_range(self) -> tuple[int, int, int] | None:
        """(min, max, step) in seconds for start_cycle()'s delay, if any."""
        return None

    def get_cycle_options(self, cycle: str) -> dict[CycleOption, tuple[str, ...]]:
        """Options start_cycle() can override for `cycle`, with allowed values."""
        return {}

    async def start_cycle(
        self,
        cycle: str,
        delay_seconds: int = 0,
        options: Mapping[CycleOption, str] | None = None,
    ) -> bool:
        """Start `cycle` after an optional delay.

        Options not given in `options` use the appliance's defaults. Returns
        False when the command could not be sent.
        """
        raise NotImplementedError()

    async def cancel_cycle(self) -> bool:
        """Cancel the running or delayed cycle."""
        raise NotImplementedError()
