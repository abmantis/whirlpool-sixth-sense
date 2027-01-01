from abc import ABC, abstractmethod
from collections.abc import Mapping
from enum import Enum

from .appliance import Appliance
from .types import CommandResult, CommandStatus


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

    @abstractmethod
    def supports_dispense_level(self) -> bool:
        """Return whether ``get_dispense_1_level()`` is implemented.

        When this is ``False``, ``get_dispense_1_level()`` always returns ``None``,
        so callers can skip the dispense level.
        """
        pass

    @abstractmethod
    def get_door_open(self) -> bool | None:
        pass

    @abstractmethod
    def get_time_remaining(self) -> int | None:
        pass

    @abstractmethod
    def get_cycle_time_complete(self) -> int | None:
        """Return the Unix time (s) at which the running cycle is predicted to end.

        ``None`` when no cycle is running or the backend does not report it.
        """
        pass

    @abstractmethod
    def get_remote_control_enabled(self) -> bool | None:
        pass

    @abstractmethod
    def get_dispense_2_level(self) -> int | None:
        pass

    @abstractmethod
    def supports_cycle_control(self) -> bool:
        """Return whether cycles can be started and cancelled remotely.

        When this is ``False``, the cycle getters below return ``None`` and
        ``start_cycle()`` and ``cancel_cycle()`` fail without sending anything.
        """
        pass

    @abstractmethod
    def get_supported_cycles(self) -> list[str] | None:
        """Cycle names start_cycle() accepts, in the appliance's order."""
        pass

    @abstractmethod
    def get_cycle_name(self) -> str | None:
        """The cycle currently selected on the appliance."""
        pass

    @abstractmethod
    def get_delay_range(self) -> tuple[int, int, int] | None:
        """(min, max, step) in seconds for start_cycle()'s delay, if any."""
        pass

    @abstractmethod
    def get_cycle_options(
        self, cycle: str
    ) -> dict[CycleOption, tuple[str, ...]] | None:
        """Options start_cycle() can override for `cycle`, with allowed values."""
        pass

    @abstractmethod
    async def start_cycle(
        self,
        cycle: str,
        delay_seconds: int = 0,
        options: Mapping[CycleOption, str] | None = None,
    ) -> CommandResult:
        """Start `cycle` after an optional delay.

        Options not given in `options` use the appliance's defaults.
        """
        pass

    @abstractmethod
    async def cancel_cycle(self) -> CommandResult:
        """Cancel the running or delayed cycle."""
        pass

    async def set_temperature(self, option: str) -> CommandResult:
        """Set temperature (cold, cool, warm, hot, extra_hot)."""
        return CommandResult(CommandStatus.FAILED)

    async def set_spin_speed(self, option: str) -> CommandResult:
        """Set spin speed (off, low, medium, high, extra_high)."""
        return CommandResult(CommandStatus.FAILED)

    async def set_soil_level(self, option: str) -> CommandResult:
        """Set soil level (light, normal, heavy)."""
        return CommandResult(CommandStatus.FAILED)

    async def set_extra_rinse(self, option: str) -> CommandResult:
        """Set extra rinse (off, on)."""
        return CommandResult(CommandStatus.FAILED)

    async def set_presoak(self, option: str | int) -> CommandResult:
        """Set presoak (off, 30_min, 1_hour, 8_hour or equivalent seconds)."""
        return CommandResult(CommandStatus.FAILED)
