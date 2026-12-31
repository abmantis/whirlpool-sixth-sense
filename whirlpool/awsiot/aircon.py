from typing import override

from ..aircon import Aircon as BaseAircon
from ..aircon import FanSpeed, Mode
from ..types import ApplianceInfo, CommandResult, CommandStatus
from .appliance import Appliance
from .mqttclient import MqttClient


class Aircon(BaseAircon, Appliance):
    def __init__(
        self,
        mqttclient: MqttClient,
        appliance_info: ApplianceInfo,
    ):
        super().__init__(mqttclient, appliance_info)

    @override
    def get_current_temp(self) -> float | None:
        return None

    @override
    def get_current_humidity(self) -> int | None:
        return None

    @override
    def get_power_on(self) -> bool | None:
        return None

    @override
    async def set_power_on(self, on: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_temp(self) -> float | None:
        return None

    @override
    async def set_temp(self, temp: float) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_humidity(self) -> int | None:
        return None

    @override
    async def set_humidity(self, temp: int) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_mode(self) -> Mode | None:
        return None

    @override
    def get_sixthsense_mode(self) -> bool | None:
        return None

    @override
    async def set_mode(self, mode: Mode) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_fanspeed(self) -> FanSpeed | None:
        return None

    @override
    async def set_fanspeed(self, speed: FanSpeed) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_h_louver_swing(self) -> bool | None:
        return None

    @override
    async def set_h_louver_swing(self, swing: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_turbo_mode(self) -> bool | None:
        return None

    @override
    async def set_turbo_mode(self, turbo: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_eco_mode(self) -> bool | None:
        return None

    @override
    async def set_eco_mode(self, eco: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_quiet_mode(self) -> bool | None:
        return None

    @override
    async def set_quiet_mode(self, quiet: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)

    @override
    def get_display_on(self) -> bool | None:
        return None

    @override
    async def set_display_on(self, on: bool) -> CommandResult:
        return CommandResult(CommandStatus.FAILED)
