"""AWS IoT Washer."""

import logging
import time
from collections.abc import Mapping
from typing import Any, override

from ..appliance import gated_get, gated_set
from ..types import ApplianceInfo, CommandResult, CommandStatus
from ..washer import CycleOption, MachineState
from ..washer import Washer as BaseWasher
from .appliance import Appliance
from .capabilities import LaundryCapabilityProfile, LaundryOption
from .mqttclient import MqttClient

LOGGER = logging.getLogger(__name__)

_MACHINE_STATE_MAP: dict[str, MachineState] = {
    "standby": MachineState.Standby,
    "programming": MachineState.Setting,
    "running": MachineState.RunningMainCycle,
    "paused": MachineState.Pause,
    "delaying": MachineState.DelayCountdownMode,
    "end": MachineState.Complete,
}

# Required-option keys in the capability file and the `run` command. Options
# missing here are still sent with their defaults, but cannot be overridden.
_CYCLE_OPTION_MAP: dict[str, CycleOption] = {
    "soilLevel": CycleOption.SoilLevel,
    "washTemperature": CycleOption.WashTemperature,
    "spinSpeed": CycleOption.SpinSpeed,
    "extraRinse": CycleOption.ExtraRinse,
    "preSoak": CycleOption.PreSoak,
    "postCare": CycleOption.PostCare,
    "steam": CycleOption.Steam,
    "waterLevel": CycleOption.WaterLevel,
    "dispenser": CycleOption.Dispenser,
    "pets": CycleOption.Pets,
    "extraPower": CycleOption.ExtraPower,
}
_CYCLE_OPTION_KEYS = {option: key for key, option in _CYCLE_OPTION_MAP.items()}

# `washer.currentPhase` values behind each cycle status flag. Front-loads
# report the stem (sense, wash, rinse, spin); top-loads the gerund for some
# phases (sensing, filling, washing) and the stem for others (rinse, spin).
_PHASES_SENSING = ("sense", "sensing")
_PHASES_FILLING = ("fill", "filling")
_PHASES_WASHING = ("wash", "washing")
_PHASES_RINSING = ("rinse", "extraRinse")
_PHASES_SPINNING = ("spin",)


class Washer(BaseWasher, Appliance):
    def __init__(
        self,
        mqttclient: MqttClient,
        appliance_info: ApplianceInfo,
        capability_profile: LaundryCapabilityProfile,
    ):
        super().__init__(mqttclient, appliance_info)
        self._capability_profile = capability_profile

    @property
    def capability_profile(self) -> LaundryCapabilityProfile:
        return self._capability_profile

    def _phase_is(self, *phases: str) -> bool | None:
        current = self._get_path_str("washer", "currentPhase")
        return None if current is None else current in phases

    @override
    def get_machine_state(self) -> MachineState | None:
        raw = self._get_path_str("washer", "applianceState")
        return _MACHINE_STATE_MAP.get(raw) if raw is not None else None

    @override
    def get_cycle_status_sensing(self) -> bool | None:
        return self._phase_is(*_PHASES_SENSING)

    @override
    def get_cycle_status_filling(self) -> bool | None:
        return self._phase_is(*_PHASES_FILLING)

    @override
    def get_cycle_status_soaking(self) -> bool | None:
        """No reported phase is known to mean soaking."""
        return self._phase_is()

    @override
    def get_cycle_status_washing(self) -> bool | None:
        return self._phase_is(*_PHASES_WASHING)

    @override
    def get_cycle_status_rinsing(self) -> bool | None:
        return self._phase_is(*_PHASES_RINSING)

    @override
    def get_cycle_status_spinning(self) -> bool | None:
        return self._phase_is(*_PHASES_SPINNING)

    @override
    def supports_dispense_level(self) -> bool:
        return False

    @override
    def get_dispense_1_level(self) -> int | None:
        return None

    @override
    def get_door_open(self) -> bool | None:
        raw = self._get_path_str("washer", "doorStatus")
        if raw == "open":
            return True
        if raw == "closed":
            return False
        return None

    @override
    def get_time_remaining(self) -> int | None:
        """Seconds left in the cycle, never below 0.

        While the cycle time runs, this counts down to its predicted end. While
        it holds (a user pause, or a fill hold under a running cycle), it is
        frozen at what was left when the hold started: `timePaused` is the
        moment of the pause, and `timeComplete` stays the end predicted then.
        """
        state = self._get_path_str("washer", "cycleTime", "state")
        time_complete = self._get_path_int("washer", "cycleTime", "timeComplete")
        if not time_complete:
            return None
        if state == "running":
            return max(0, time_complete - int(time.time()))
        if state == "paused":
            time_paused = self._get_path_int("washer", "cycleTime", "timePaused")
            if not time_paused:
                return None
            return max(0, time_complete - time_paused)
        return None

    @override
    def get_cycle_time_complete(self) -> int | None:
        """cycleTime.timeComplete while a cycle runs; None otherwise."""
        if self._get_path_str("washer", "cycleTime", "state") != "running":
            return None
        return self._get_path_int("washer", "cycleTime", "timeComplete")

    @override
    def supports_cycle_control(self) -> bool:
        profile = self._capability_profile
        return profile.supports_remote_start and bool(profile.cycles)

    @override
    @gated_get(supports_cycle_control)
    def get_remote_control_enabled(self) -> bool | None:
        return self._get_path_bool("remoteStartEnable")

    @override
    def get_dispense_2_level(self) -> int | None:
        return None

    @override
    @gated_get(supports_cycle_control)
    def get_supported_cycles(self) -> list[str] | None:
        return list(self._capability_profile.cycles)

    @override
    @gated_get(supports_cycle_control)
    def get_cycle_name(self) -> str | None:
        return self._get_path_str("washer", "cycleName")

    @override
    @gated_get(supports_cycle_control)
    def get_delay_range(self) -> tuple[int, int, int] | None:
        delay = self._capability_profile.delay_time
        return None if delay is None else (delay.min, delay.max, delay.step)

    def _get_required_options(self, cycle: str) -> dict[str, LaundryOption] | None:
        options = self._capability_profile.cycles.get(cycle)
        if options is None:
            return None
        return {key: spec for key, spec in options.items() if spec.required}

    @override
    @gated_get(supports_cycle_control)
    def get_cycle_options(
        self, cycle: str
    ) -> dict[CycleOption, tuple[str, ...]] | None:
        return {
            _CYCLE_OPTION_MAP[key]: spec.values
            for key, spec in (self._get_required_options(cycle) or {}).items()
            if key in _CYCLE_OPTION_MAP
        }

    @override
    @gated_set(supports_cycle_control, "cycle control")
    async def start_cycle(
        self,
        cycle: str,
        delay_seconds: int = 0,
        options: Mapping[CycleOption, str] | None = None,
    ) -> CommandResult:
        """Send the app's laundry `run` command."""
        specs = self._get_required_options(cycle)
        if specs is None:
            raise ValueError(f"cycle {cycle!r} is not supported by {self.said}")
        values = {key: spec.default for key, spec in specs.items()}
        for option, value in (options or {}).items():
            key = _CYCLE_OPTION_KEYS[option]
            spec = specs.get(key)
            if spec is None:
                raise ValueError(f"{option} is not an option of cycle {cycle!r}")
            if value not in spec.values:
                raise ValueError(
                    f"{option} must be one of {spec.values} for cycle {cycle!r}"
                )
            values[key] = value
        missing = [key for key, value in values.items() if value is None]
        if missing:
            raise ValueError(f"cycle {cycle!r} needs a value for {missing}")
        if delay_seconds:
            delay = self._capability_profile.delay_time
            if delay is None or not delay.contains(delay_seconds):
                raise ValueError(f"delay {delay_seconds}s is not allowed")
        if not self.get_remote_control_enabled():
            LOGGER.warning(
                "Remote start not enabled on %s; enable it on the panel", self.said
            )
            return CommandResult(CommandStatus.FAILED)
        payload: dict[str, Any] = {
            "addressee": "washer",
            "sessionId": self._get_path_str("washer", "sessionId") or "",
            "cycleName": cycle,
            "cycleType": "standard",
            **values,
        }
        if delay_seconds:
            payload["delay"] = delay_seconds
        return await self._send_command("run", payload)

    @override
    @gated_set(supports_cycle_control, "cycle control")
    async def cancel_cycle(self) -> CommandResult:
        return await self._send_command(
            "cancel",
            {
                "addressee": "washer",
                "sessionId": self._get_path_str("washer", "sessionId") or "",
            },
        )
