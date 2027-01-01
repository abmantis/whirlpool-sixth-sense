import logging
from typing import override

from ..aircon import Aircon as BaseAircon
from ..aircon import Control, FanSpeed, Mode
from ..types import CommandResult
from .appliance import Appliance
from .capabilities import (
    SETTING_DISPLAY_BRIGHTNESS,
    SETTING_ECO_MODE,
    SETTING_FAN_SPEED,
    SETTING_HORZ_LOUVER_SWING,
    SETTING_MODE,
    SETTING_QUIET_MODE,
    SETTING_TURBO_MODE,
    SETVAL_DISPLAY_BRIGHTNESS_OFF,
    SETVAL_DISPLAY_BRIGHTNESS_ON,
    AirconCapabilityProfile,
)

LOGGER = logging.getLogger(__name__)

ATTR_MODE = "Cavity_OpStatusMode"
ATTR_DISPLAY_TEMP = "Sys_OpStatusDisplayTemp"
ATTR_DISPLAY_HUMID = "Sys_OpStatusDisplayHumidity"

SETTING_REBOOT_WIFI = "XCat_WifiSetRebootWifiCommModule"
SETTING_POWER = "Sys_OpSetPowerOn"
SETTING_TEMP = "Sys_OpSetTargetTemp"
SETTING_HUMIDITY = "Sys_OpSetTargetHumidity"
SETTING_SLEEP_MODE = "Sys_OpSetSleepMode"

ATTRVAL_MODE_COOL = "1"
ATTRVAL_MODE_FAN = "2"
ATTRVAL_MODE_HEAT = "3"
ATTRVAL_MODE_SIXTH_SENSE_AIR = "5"
ATTRVAL_MODE_SIXTH_SENSE_HEAT = "6"
ATTRVAL_MODE_SIXTH_SENSE_COOL = "7"

SETVAL_MODE_COOL = "1"
SETVAL_MODE_FAN = "2"
SETVAL_MODE_HEAT = "3"
SETVAL_MODE_SIXTH_SENSE = "4"
SETVAL_FAN_SPEED_OFF = "0"
SETVAL_FAN_SPEED_AUTO = "1"
SETVAL_FAN_SPEED_LOW = "2"
SETVAL_FAN_SPEED_MEDIUM = "4"
SETVAL_FAN_SPEED_HIGH = "6"
SETVAL_SLEEP_MODE_OFF = "0"
SETVAL_SLEEP_MODE_ADULTS = "1"
SETVAL_SLEEP_MODE_ELDERLY = "2"
SETVAL_SLEEP_MODE_TEENS = "3"
SETVAL_SLEEP_MODE_CHILDREN = "4"


MODES_MAP = {
    Mode.Cool: SETVAL_MODE_COOL,
    Mode.Heat: SETVAL_MODE_HEAT,
    Mode.Fan: SETVAL_MODE_FAN,
    Mode.SixthSense: SETVAL_MODE_SIXTH_SENSE,
}

FANSPEED_MAP = {
    FanSpeed.Off: SETVAL_FAN_SPEED_OFF,
    FanSpeed.Auto: SETVAL_FAN_SPEED_AUTO,
    FanSpeed.Low: SETVAL_FAN_SPEED_LOW,
    FanSpeed.Medium: SETVAL_FAN_SPEED_MEDIUM,
    FanSpeed.High: SETVAL_FAN_SPEED_HIGH,
}


class Aircon(BaseAircon, Appliance[AirconCapabilityProfile]):
    @override
    def get_supported_modes(self) -> set[Mode] | None:
        if self.capability_profile is None:
            return None
        # The setters use fixed wire values. Only report options they can send.
        return {
            mode
            for raw, mode in self.capability_profile.modes.items()
            if MODES_MAP[mode] == raw
        } or None

    @override
    def get_supported_fan_speeds(self) -> set[FanSpeed] | None:
        if self.capability_profile is None:
            return None
        return {
            speed
            for raw, speed in self.capability_profile.fan_speeds.items()
            if FANSPEED_MAP[speed] == raw
        } or None

    @override
    def get_supported_controls(self) -> set[Control] | None:
        profile = self.capability_profile
        if profile is None or profile.controls is None:
            return None
        return set(profile.controls)

    @override
    def get_current_temp(self) -> float | None:
        raw_temp = self._get_int_attribute(ATTR_DISPLAY_TEMP)
        return raw_temp / 10 if raw_temp is not None else None

    @override
    def get_current_humidity(self) -> int | None:
        return self._get_int_attribute(ATTR_DISPLAY_HUMID)

    @override
    def get_power_on(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(SETTING_POWER))

    @override
    async def set_power_on(self, on: bool) -> CommandResult:
        return await self.send_attributes({SETTING_POWER: self.bool_to_attr_value(on)})

    @override
    def get_temp(self) -> float | None:
        raw_temp = self._get_int_attribute(SETTING_TEMP)
        return raw_temp / 10 if raw_temp is not None else None

    @override
    async def set_temp(self, temp: float) -> CommandResult:
        tempint = round(temp * 10)
        return await self.send_attributes({SETTING_TEMP: str(tempint)})

    @override
    def get_humidity(self) -> int | None:
        return self._get_int_attribute(SETTING_HUMIDITY)

    @override
    async def set_humidity(self, temp: int) -> CommandResult:
        return await self.send_attributes({SETTING_HUMIDITY: str(temp)})

    @override
    def get_mode(self) -> Mode | None:
        mode_raw = self._get_attribute(ATTR_MODE)
        if mode_raw in [ATTRVAL_MODE_COOL, ATTRVAL_MODE_SIXTH_SENSE_COOL]:
            return Mode.Cool
        if mode_raw in [ATTRVAL_MODE_HEAT, ATTRVAL_MODE_SIXTH_SENSE_HEAT]:
            return Mode.Heat
        if mode_raw in [ATTRVAL_MODE_FAN, ATTRVAL_MODE_SIXTH_SENSE_AIR]:
            return Mode.Fan
        return None

    @override
    def get_sixthsense_mode(self) -> bool:
        return self._get_attribute(SETTING_MODE) == SETVAL_MODE_SIXTH_SENSE

    @override
    async def set_mode(self, mode: Mode) -> CommandResult:
        if mode not in MODES_MAP:
            raise ValueError("Invalid mode")
        return await self.send_attributes({SETTING_MODE: MODES_MAP[mode]})

    @override
    def get_fanspeed(self) -> FanSpeed | None:
        fanspeed_raw = self._get_attribute(SETTING_FAN_SPEED)
        for k, v in FANSPEED_MAP.items():
            if v == fanspeed_raw:
                return k
        return None

    @override
    async def set_fanspeed(self, speed: FanSpeed) -> CommandResult:
        if speed not in FANSPEED_MAP:
            raise ValueError("Invalid fan speed")
        return await self.send_attributes({SETTING_FAN_SPEED: FANSPEED_MAP[speed]})

    @override
    def get_h_louver_swing(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(SETTING_HORZ_LOUVER_SWING))

    @override
    async def set_h_louver_swing(self, swing: bool) -> CommandResult:
        return await self.send_attributes(
            {SETTING_HORZ_LOUVER_SWING: self.bool_to_attr_value(swing)}
        )

    @override
    def get_turbo_mode(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(SETTING_TURBO_MODE))

    @override
    async def set_turbo_mode(self, turbo: bool) -> CommandResult:
        return await self.send_attributes(
            {SETTING_TURBO_MODE: self.bool_to_attr_value(turbo)}
        )

    @override
    def get_eco_mode(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(SETTING_ECO_MODE))

    @override
    async def set_eco_mode(self, eco: bool) -> CommandResult:
        return await self.send_attributes(
            {SETTING_ECO_MODE: self.bool_to_attr_value(eco)}
        )

    @override
    def get_quiet_mode(self) -> bool | None:
        return self.attr_value_to_bool(self._get_attribute(SETTING_QUIET_MODE))

    @override
    async def set_quiet_mode(self, quiet: bool) -> CommandResult:
        return await self.send_attributes(
            {SETTING_QUIET_MODE: self.bool_to_attr_value(quiet)}
        )

    @override
    def get_display_on(self) -> bool | None:
        brightness = self._get_attribute(SETTING_DISPLAY_BRIGHTNESS)
        if brightness == SETVAL_DISPLAY_BRIGHTNESS_ON:
            return True
        if brightness == SETVAL_DISPLAY_BRIGHTNESS_OFF:
            return False
        return None

    @override
    async def set_display_on(self, on: bool) -> CommandResult:
        bri = SETVAL_DISPLAY_BRIGHTNESS_ON if on else SETVAL_DISPLAY_BRIGHTNESS_OFF
        return await self.send_attributes({SETTING_DISPLAY_BRIGHTNESS: bri})
