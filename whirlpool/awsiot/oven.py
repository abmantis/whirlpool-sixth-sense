from typing import override

from ..cycle import Cycle
from ..oven import (
    Cavity,
    CavityState,
    CleanOvenMode,
    CookMode,
    CookOperation,
)
from ..oven import Oven as BaseOven
from ..types import ApplianceInfo, CommandResult, CommandStatus
from .appliance import Appliance
from .microwave import KitchenTimer
from .mqttclient import MqttClient


class Oven(BaseOven, Appliance):
    def __init__(
        self,
        mqttclient: MqttClient,
        appliance_info: ApplianceInfo,
    ):
        super().__init__(mqttclient, appliance_info)

    @override
    def get_meat_probe_status(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return None

    @override
    def get_door_opened(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return None

    @override
    def get_door_locked(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return None

    @override
    def get_clean_oven_status(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return None

    @override
    def get_clean_oven_mode(
        self, cavity: Cavity = Cavity.Upper
    ) -> CleanOvenMode | None:
        return None

    @override
    def get_display_brightness_percent(self) -> int | None:
        return None

    @override
    async def set_display_brightness_percent(self, pct: int) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_cook_time(self, cavity: Cavity = Cavity.Upper) -> int | None:
        return None

    @override
    def get_cook_time_remaining(self, cavity: Cavity = Cavity.Upper) -> int | None:
        return None

    @override
    def get_preheat_time_remaining(self, cavity: Cavity = Cavity.Upper) -> int | None:
        return None

    @override
    def get_control_locked(self) -> bool | None:
        return None

    @override
    async def set_control_locked(self, on: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_light(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return None

    @override
    async def set_light(self, on: bool, cavity: Cavity = Cavity.Upper) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_temp(self, cavity: Cavity = Cavity.Upper) -> float | None:
        return None

    @override
    def get_target_temp(self, cavity: Cavity = Cavity.Upper) -> float | None:
        return None

    @override
    def get_preheat(self, cavity: Cavity = Cavity.Upper) -> bool | None:
        return None

    @override
    def get_cavity_state(self, cavity: Cavity = Cavity.Upper) -> CavityState | None:
        return None

    @override
    def get_oven_cavity_exists(self, cavity: Cavity) -> bool | None:
        return None

    @override
    def get_kitchen_timer(self, timer_id: int = 1) -> KitchenTimer:
        return KitchenTimer()

    @override
    def get_cook_mode(self, cavity: Cavity = Cavity.Upper) -> CookMode | None:
        return None

    @override
    def get_supported_cook_modes(
        self, cavity: Cavity = Cavity.Upper
    ) -> set[CookMode] | None:
        return None

    @override
    def get_cycles(self, cavity: Cavity = Cavity.Upper) -> tuple[Cycle, ...] | None:
        return None

    @override
    def get_cycle(self, cavity: Cavity = Cavity.Upper) -> Cycle | None:
        return None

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
        return CommandResult(CommandStatus.FAILED)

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
        return CommandResult(CommandStatus.FAILED)

    @override
    async def stop_cook(self, cavity: Cavity = Cavity.Upper) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_sabbath_mode(self) -> bool | None:
        return None

    @override
    async def set_sabbath_mode(self, on: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)
