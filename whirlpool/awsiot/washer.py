"""AWS IoT Washer."""

import logging
import time
from typing import Any, override

from ..types import ApplianceInfo
from ..washer import MachineState
from ..washer import Washer as BaseWasher
from .appliance import Appliance
from .capabilities import LaundryCapabilityProfile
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
        raise NotImplementedError()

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
        return bool(self._capability_profile.cycles)

    @override
    def get_supported_cycles(self) -> list[str]:
        return list(self._capability_profile.cycles)

    @override
    def get_cycle_name(self) -> str | None:
        return self._get_path_str("washer", "cycleName")

    @override
    def get_remote_start_enabled(self) -> bool | None:
        return self._get_path_bool("remoteStartEnable")

    @override
    def get_delay_range(self) -> tuple[int, int, int] | None:
        delay = self._capability_profile.delay_time
        return None if delay is None else (delay.min, delay.max, delay.step)

    @override
    async def start_cycle(self, cycle: str, delay_seconds: int = 0) -> bool:
        """Send the app's laundry `run` command.

        The payload carries every required option of the cycle (the washer
        rejects a run without them) at its capability-file default, plus the
        current `sessionId`. `delay` is in seconds. The washer only accepts it
        while Remote Start is enabled on the panel; otherwise it answers
        `rejected` with errorCode L000, so this returns False up front.
        """
        options = self._capability_profile.cycles.get(cycle)
        if options is None:
            raise ValueError(f"cycle {cycle!r} is not supported by {self.said}")
        if delay_seconds:
            delay = self._capability_profile.delay_time
            if delay is None or not delay.contains(delay_seconds):
                raise ValueError(f"delay {delay_seconds}s is not allowed")
        if not self.get_remote_start_enabled():
            LOGGER.warning(
                "Remote start not enabled on %s; enable it on the panel", self.said
            )
            return False
        payload: dict[str, Any] = {
            "addressee": "washer",
            "sessionId": self._get_path_str("washer", "sessionId") or "",
            "cycleName": cycle,
            "cycleType": "standard",
            **options,
        }
        if delay_seconds:
            payload["delay"] = delay_seconds
        await self._send_command("run", payload)
        return True

    @override
    async def cancel_cycle(self) -> bool:
        await self._send_command(
            "cancel",
            {
                "addressee": "washer",
                "sessionId": self._get_path_str("washer", "sessionId") or "",
            },
        )
        return True
