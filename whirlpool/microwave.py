"""Abstract Microwave appliance contract (transport-agnostic)."""

from abc import ABC, abstractmethod
from enum import Enum

from .appliance import Appliance
from .cycle import Cycle
from .oven import KitchenTimer
from .types import CommandResult


class MicrowaveCavityState(Enum):
    Idle = "idle"
    # Waiting for the start time of a cycle started with a delay
    DelayedStart = "delayedStart"
    Preheating = "preheating"
    # Preheat temperature reached, waiting for the user to add the food
    PreheatReached = "preheatReached"
    Cooking = "cooking"
    Paused = "paused"
    Completed = "completed"
    TurningOff = "turningOff"


class MicrowaveCookTimerState(Enum):
    Idle = "idle"
    Running = "running"
    Paused = "paused"
    Completed = "completed"


class MicrowaveDoorStatus(Enum):
    Open = "open"
    Closed = "closed"


class Recipe(Enum):
    Microwave = "microwave"
    Reheat = "reheat"
    Defrost = "defrost"
    Soften = "soften"


class HoodFanSpeed(Enum):
    Off = "off"
    Low = "low"
    Medium = "med"
    MediumHigh = "medHigh"
    High = "high"
    Boost = "boost"


class HoodLightLevel(Enum):
    Off = "off"
    Low = "low"
    Medium = "med"
    High = "high"


class HoodLightColor(Enum):
    WarmWhite = "warmWhite"
    NaturalWhite = "naturalWhite"
    CoolWhite = "coolWhite"


class Microwave(Appliance, ABC):
    """Public API for a microwave oven. Implementations live in transport modules."""

    @abstractmethod
    def get_cavity_state(self) -> MicrowaveCavityState | None: ...

    @abstractmethod
    def get_door_status(self) -> MicrowaveDoorStatus | None: ...

    @abstractmethod
    def get_door_locked(self) -> bool | None: ...

    @abstractmethod
    def get_cavity_light(self) -> bool | None: ...

    @abstractmethod
    async def set_cavity_light(self, on: bool) -> CommandResult: ...

    @abstractmethod
    def get_display_temperature(self) -> float | None: ...

    @abstractmethod
    def get_display_temperature_unit(self) -> str | None: ...

    @abstractmethod
    def get_turntable_enabled(self) -> bool | None: ...

    @abstractmethod
    def get_active_recipe_id(self) -> str | None: ...

    @abstractmethod
    def get_recipe_execution_state(self) -> str | None: ...

    @abstractmethod
    async def set_cook(
        self,
        recipe: Recipe,
        duration_seconds: int,
        power_level: int | None = None,
    ) -> CommandResult:
        """Start `recipe` for `duration_seconds`.

        `power_level` (percent) is required for recipes with an editable power
        level (e.g. Microwave) and must be omitted for recipes whose power is
        fixed by the appliance (e.g. Reheat, Defrost, Soften).
        """

    @abstractmethod
    async def stop_cook(self) -> CommandResult: ...

    @abstractmethod
    def get_cycles(self) -> tuple[Cycle, ...] | None:
        """The cycles the microwave offers, or None when unknown."""

    @abstractmethod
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
        """Start one of the cycles get_cycles lists, given or by key or name.

        target_temp is in degrees Celsius. Required values left out take the
        data model's default. Raises ValueError for an unknown cycle or a
        value it does not take.
        """

    @abstractmethod
    def get_mwo_power_level(self) -> int | None: ...

    @abstractmethod
    def get_cook_timer_state(self) -> MicrowaveCookTimerState | None: ...

    @abstractmethod
    def get_cook_timer_total_seconds(self) -> int | None: ...

    @abstractmethod
    def get_cook_timer_time_complete(self) -> int | None: ...

    @abstractmethod
    def get_cook_power_watts(self) -> int | None:
        """The microwave power of the running cycle, in watts."""

    @abstractmethod
    def get_cook_time_remaining(self) -> int | None:
        """Seconds left in the running cycle."""

    @abstractmethod
    def get_cook_time_elapsed(self) -> int | None:
        """Seconds the running cycle has been going."""

    @abstractmethod
    def get_cycle_count(self) -> int | None:
        """How many cycles the microwave has run."""

    @abstractmethod
    def get_kitchen_timer(self, timer_id: int = 1) -> KitchenTimer: ...

    @abstractmethod
    def get_delay_time_remaining(self) -> int | None:
        """Seconds left before a delayed cycle starts."""

    @abstractmethod
    def get_hood_light_levels(self) -> set[HoodLightLevel]:
        """Return the hood light levels the model offers, empty if it has none."""

    @abstractmethod
    def get_hood_light_level(self) -> HoodLightLevel | None: ...

    @abstractmethod
    async def set_hood_light_level(self, level: HoodLightLevel) -> CommandResult: ...

    @abstractmethod
    def get_hood_light_color(self) -> HoodLightColor | None: ...

    @abstractmethod
    async def set_hood_light_color(self, color: HoodLightColor) -> CommandResult: ...

    @abstractmethod
    def get_hood_fan_speeds(self) -> set[HoodFanSpeed]:
        """Return the hood fan speeds the model offers, empty if it has none."""

    @abstractmethod
    def get_hood_fan_speed(self) -> HoodFanSpeed | None: ...

    @abstractmethod
    async def set_hood_fan_speed(self, speed: HoodFanSpeed) -> CommandResult: ...

    @abstractmethod
    def get_remote_start_enabled(self) -> bool | None: ...

    @abstractmethod
    def get_control_locked(self) -> bool | None: ...

    @abstractmethod
    async def set_control_locked(self, on: bool) -> CommandResult: ...

    @abstractmethod
    def get_quiet_mode(self) -> bool | None: ...

    @abstractmethod
    async def set_quiet_mode(self, on: bool) -> CommandResult: ...

    @abstractmethod
    def get_sabbath_mode(self) -> bool | None: ...

    @abstractmethod
    async def set_sabbath_mode(self, on: bool) -> CommandResult: ...

    @abstractmethod
    def supports_hood_fan(self) -> bool: ...

    @abstractmethod
    def supports_hood_light_level(self) -> bool: ...

    @abstractmethod
    def supports_hood_light_color(self) -> bool: ...

    @abstractmethod
    def supports_quiet_mode(self) -> bool: ...

    @abstractmethod
    def supports_control_lock(self) -> bool: ...

    @abstractmethod
    def supports_sabbath_mode(self) -> bool: ...
