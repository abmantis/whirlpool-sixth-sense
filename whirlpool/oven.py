from abc import ABC, abstractmethod
from enum import Enum

from .appliance import Appliance
from .types import CommandResult


class Cavity(Enum):
    Upper = 0
    Lower = 1


# todo: figure out/plug in the other enums
class CookMode(Enum):
    Standby = 0
    FastPreheat = 1
    Bake = 2
    SabbathBake = 5
    ConvectBake = 6
    Broil = 8
    ConvectBroil = 9
    TrueConvect = 14
    ConvectRoast = 16
    FrozenBake = 18
    FrozenCustom = 19
    ConvenienceFood = 20
    MultiRack = 21
    SlowCook = 22
    BreadProof = 23
    KeepWarm = 24
    EcoForcedAir = 25
    Defrost = 26
    ExtraBrowning = 27
    CleanOven = 30
    AirFry = 41


class CleanOvenMode(Enum):
    Idle = 0
    Standard = 1
    Mid = 2
    Express = 5
    Steam = 7
    Are = 8


# todo: figure out/plug in the other enums
class CookOperation(Enum):
    Cancel = 1
    Start = 2
    Modify = 4
    Pause = 5


# todo: figure out/plug in the other enums
class CavityState(Enum):
    Standby = 0
    Preheating = 1
    Cooking = 2
    Programming = 3
    Delaying = 4
    PostCycleProgramming = 10


# todo: figure out/plug in what state = 2 is
class KitchenTimerState(Enum):
    Standby = 0
    Running = 1
    Completed = 3


class KitchenTimerOperations(Enum):
    Cancel = 1
    Start = 2


class KitchenTimer(ABC):
    @abstractmethod
    def get_total_time(self) -> int | None:
        pass

    @abstractmethod
    def get_remaining_time(self) -> int | None:
        pass

    @abstractmethod
    def get_state(self) -> KitchenTimerState | None:
        pass

    @abstractmethod
    async def set_timer(
        self,
        timer_time: int,
        operation: KitchenTimerOperations = KitchenTimerOperations.Start,
    ) -> CommandResult:
        pass

    @abstractmethod
    async def cancel_timer(self) -> CommandResult:
        pass


class Oven(Appliance, ABC):
    @abstractmethod
    def get_meat_probe_status(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        pass

    @abstractmethod
    def get_door_opened(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        pass

    @abstractmethod
    def get_door_locked(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        pass

    @abstractmethod
    def get_clean_oven_status(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        pass

    @abstractmethod
    def get_clean_oven_mode(
        self, cavity: Cavity = Cavity.Upper
    ) -> CleanOvenMode | None:
        pass

    @abstractmethod
    def get_display_brightness_percent(self) -> int | None:
        pass

    @abstractmethod
    async def set_display_brightness_percent(self, pct: int) -> CommandResult:
        pass

    @abstractmethod
    def get_cook_time(self, cavity: Cavity = Cavity.Upper) -> int | None:
        pass

    @abstractmethod
    def get_cook_time_remaining(self, cavity: Cavity = Cavity.Upper) -> int | None:
        pass

    @abstractmethod
    def get_preheat_time_remaining(self, cavity: Cavity = Cavity.Upper) -> int | None:
        pass

    @abstractmethod
    def get_control_locked(self) -> bool | None:
        pass

    @abstractmethod
    async def set_control_locked(self, on: bool) -> CommandResult:
        pass

    @abstractmethod
    def get_light(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        pass

    @abstractmethod
    async def set_light(self, on: bool, cavity: Cavity = Cavity.Upper) -> CommandResult:
        pass

    @abstractmethod
    def get_temp(self, cavity: Cavity = Cavity.Upper) -> float | None:
        pass

    @abstractmethod
    def get_target_temp(self, cavity: Cavity = Cavity.Upper) -> float | None:
        pass

    @abstractmethod
    def get_preheat(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        """Return whether the cook's preheat setting is on."""
        pass

    @abstractmethod
    def get_cavity_state(self, cavity: Cavity = Cavity.Upper) -> CavityState | None:
        pass

    @abstractmethod
    def get_oven_cavity_exists(self, cavity: Cavity) -> bool | None:
        pass

    @abstractmethod
    def get_kitchen_timer(self, timer_id: int = 1) -> KitchenTimer:
        pass

    @abstractmethod
    def get_cook_mode(self, cavity: Cavity = Cavity.Upper) -> CookMode | None:
        pass

    @abstractmethod
    def get_supported_cook_modes(
        self, cavity: Cavity = Cavity.Upper
    ) -> set[CookMode] | None:
        """Return the cook modes the cavity offers, or None if unknown.

        These are the modes the official app offers for the model. Standby is
        not included, since it is not a cook mode that can be started.
        """
        pass

    @abstractmethod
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
        """Start or modify a cook.

        `preheat` sets the cook's preheat setting; None leaves it out of the
        command. Some ovens turn preheat off when a modify leaves it out, so to
        keep it when modifying a running cook, pass get_preheat().
        """
        pass

    @abstractmethod
    async def stop_cook(self, cavity: Cavity = Cavity.Upper) -> CommandResult:
        pass

    @abstractmethod
    def get_sabbath_mode(self) -> bool | None:
        pass

    @abstractmethod
    async def set_sabbath_mode(self, on: bool) -> CommandResult:
        pass
