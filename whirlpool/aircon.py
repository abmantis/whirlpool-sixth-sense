from abc import ABC, abstractmethod
from enum import Enum

from .appliance import Appliance
from .types import CommandResult


class Mode(Enum):
    Cool = 1
    Heat = 2
    Fan = 3
    SixthSense = 4


class FanSpeed(Enum):
    Off = 0
    Auto = 1
    Low = 2
    Medium = 3
    High = 4


class Control(Enum):
    """Optional on/off controls on an air conditioner."""

    TurboMode = "turboMode"
    EcoMode = "ecoMode"
    QuietMode = "quietMode"
    Display = "display"
    HorizontalSwing = "horizontalSwing"


class Aircon(Appliance, ABC):
    def get_supported_modes(self) -> set[Mode] | None:
        """Return the modes offered by the model, or None if unknown."""
        return None

    def get_supported_fan_speeds(self) -> set[FanSpeed] | None:
        """Return the model's fan speeds, or None if unknown."""
        return None

    def get_supported_controls(self) -> set[Control] | None:
        """Return the model's optional on/off controls, or None if unknown.

        A supported option can be temporarily unavailable in the current mode.
        """
        return None

    @abstractmethod
    def get_current_temp(self) -> float | None:
        pass

    @abstractmethod
    def get_current_humidity(self) -> int | None:
        pass

    @abstractmethod
    def get_power_on(self) -> bool | None:
        pass

    @abstractmethod
    async def set_power_on(self, on: bool) -> CommandResult:
        pass

    @abstractmethod
    def get_temp(self) -> float | None:
        pass

    @abstractmethod
    async def set_temp(self, temp: float) -> CommandResult:
        pass

    @abstractmethod
    def get_humidity(self) -> int | None:
        pass

    @abstractmethod
    async def set_humidity(self, temp: int) -> CommandResult:
        pass

    @abstractmethod
    def get_mode(self) -> Mode | None:
        pass

    @abstractmethod
    def get_sixthsense_mode(self) -> bool | None:
        pass

    @abstractmethod
    async def set_mode(self, mode: Mode) -> CommandResult:
        pass

    @abstractmethod
    def get_fanspeed(self) -> FanSpeed | None:
        pass

    @abstractmethod
    async def set_fanspeed(self, speed: FanSpeed) -> CommandResult:
        pass

    @abstractmethod
    def get_h_louver_swing(self) -> bool | None:
        pass

    @abstractmethod
    async def set_h_louver_swing(self, swing: bool) -> CommandResult:
        pass

    @abstractmethod
    def get_turbo_mode(self) -> bool | None:
        pass

    @abstractmethod
    async def set_turbo_mode(self, turbo: bool) -> CommandResult:
        pass

    @abstractmethod
    def get_eco_mode(self) -> bool | None:
        pass

    @abstractmethod
    async def set_eco_mode(self, eco: bool) -> CommandResult:
        pass

    @abstractmethod
    def get_quiet_mode(self) -> bool | None:
        pass

    @abstractmethod
    async def set_quiet_mode(self, quiet: bool) -> CommandResult:
        pass

    @abstractmethod
    def get_display_on(self) -> bool | None:
        pass

    @abstractmethod
    async def set_display_on(self, on: bool) -> CommandResult:
        pass
