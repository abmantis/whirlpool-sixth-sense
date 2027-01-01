import asyncio
import json
import logging
from typing import Any, override

import aiohttp

from ..appliance import Appliance as BaseAppliance
from ..auth import Auth
from ..backendselector import BackendSelector
from ..types import ApplianceAlert, ApplianceInfo, CommandResult, CommandStatus
from .capabilities import CapabilityProfile

LOGGER = logging.getLogger(__name__)

REQUEST_RETRY_COUNT = 3

# Status of the backend's reply to a command. It answers HTTP 200 also when
# the appliance refuses the command or does not answer.
_COMMAND_STATUSES = {
    "00": CommandStatus.OK,  # "Command executed successfully"
    "02": CommandStatus.REFUSED,  # "Negative acknowlegment received"
    "-1": CommandStatus.TIMEOUT,  # "Command execution time-out. ..."
}

ATTR_ONLINE = "Online"

SETVAL_VALUE_OFF = "0"
SETVAL_VALUE_ON = "1"

# Attributes that carry alerts and messages for the user rather than readings
# or settings: those with "AlertStatus" in their name (notifications, fault
# codes) and these.
ALERT_ATTRIBUTES = frozenset({"Mwo_DisplaySetZonedMessage"})


def is_alert_attribute(attribute: str) -> bool:
    return "AlertStatus" in attribute or attribute in ALERT_ATTRIBUTES


class Appliance[Profile: CapabilityProfile = Any](BaseAppliance):
    """Whirlpool appliance class"""

    def __init__(
        self,
        backend_selector: BackendSelector,
        auth: Auth,
        session: aiohttp.ClientSession,
        appliance_info: ApplianceInfo,
        capability_profile: Profile | None = None,
    ) -> None:
        super().__init__(appliance_info)
        self.capability_profile = capability_profile
        self._backend_selector = backend_selector
        self._auth = auth
        self._session = session

        self._data_dict: dict = {}

    def __repr__(self):
        return f"<{self.__class__.__name__}> {self.said} | {self.name}"

    @override
    async def fetch_data(self) -> bool:
        """Fetch appliance data from web api"""
        if not self._session:
            LOGGER.error("Session not started")
            return False
        uri = self._backend_selector.get_appliance_data_url(self.said)
        for _ in range(REQUEST_RETRY_COUNT):
            async with asyncio.timeout(30):
                async with self._session.get(
                    uri, headers=self._auth.create_headers()
                ) as r:
                    if r.status == 200:
                        self._data_dict = json.loads(await r.text())
                        for callback in self._attr_changed:
                            callback()
                        return True
                    elif r.status == 401:
                        LOGGER.error(
                            "Fetching data failed (%s). Doing reauth", r.status
                        )
                        await self._auth.do_auth()
                    else:
                        LOGGER.error("Fetching data failed (%s)", r.status)
        return False

    async def send_attributes(self, attributes: dict[str, str]) -> CommandResult:
        """Send attributes to appliance api"""
        if not self._session:
            LOGGER.error("Session not started")
            return CommandResult(CommandStatus.FAILED)

        LOGGER.info("Sending attributes: %s", attributes)

        cmd_data = {
            "body": attributes,
            "header": {"said": self.said, "command": "setAttributes"},
        }
        for _ in range(REQUEST_RETRY_COUNT):
            async with asyncio.timeout(30):
                async with self._session.post(
                    self._backend_selector.appliance_command_url,
                    json=cmd_data,
                    headers=self._auth.create_headers(),
                ) as r:
                    reply = await r.text()
                    LOGGER.debug("Reply: %s", reply)
                    if r.status == 200:
                        return self._command_result(attributes, reply)
                    elif r.status == 401:
                        await self._auth.do_auth()
                        continue
                    LOGGER.error("Sending attributes failed (%s)", r.status)
        return CommandResult(CommandStatus.FAILED)

    def _command_result(self, attributes: dict[str, str], reply: str) -> CommandResult:
        """The command's outcome, from the backend's reply.

        A reply without a status is taken as accepted, as before.
        """
        status = _parse_reply_status(reply)
        if status is None:
            return CommandResult(CommandStatus.OK)
        result = CommandResult(_COMMAND_STATUSES.get(status, CommandStatus.UNKNOWN))
        if not result:
            LOGGER.warning(
                "%s did not run attributes %s: %s (status %s)",
                self.said,
                attributes,
                result.status.value,
                status,
            )
        return result

    @override
    def get_online(self) -> bool | None:
        """Get online state for appliance"""
        return self.attr_value_to_bool(self._get_attribute(ATTR_ONLINE))

    @override
    def get_raw_data(self) -> dict[str, Any] | None:
        """Return the raw data dict for the appliance."""
        return self._data_dict if self._data_dict else None

    def update_attributes(
        self,
        attrs: dict[str, Any],
        timestamp: int,
        processed: dict[str, Any] | None = None,
    ):
        """Apply attribute changes from the event socket.

        ``processed`` is the message's processedValueMap: the backend's
        decoded value names, and the previous values under
        "previousValueMap". Alerts are read from it.
        """
        for attr, val in attrs.items():
            if self.has_attribute(attr):
                self._set_attribute(attr, str(val), timestamp)

        for callback in self._attr_changed:
            callback()

        self._notify_alerts(_changed_alerts(attrs, processed or {}))

    def _set_attribute(self, attribute: str, value: str, timestamp: int):
        LOGGER.debug("Updating attribute %s with %s (%s)", attribute, value, timestamp)
        self._data_dict["attributes"][attribute]["value"] = value
        self._data_dict["attributes"][attribute]["updateTime"] = timestamp

    def _get_attribute(self, attribute: str) -> str | None:
        """Get attribute from local data dictionary"""
        if not self.has_attribute(attribute):
            return None
        return self._data_dict["attributes"][attribute]["value"]

    def _get_int_attribute(self, attribute: str) -> int | None:
        """Get attribute from local data as int"""
        val = self._get_attribute(attribute)
        return None if val is None else int(val)

    def has_attribute(self, attribute: str) -> bool:
        """Check for attribute in local data dictionary"""
        if not self._data_dict:
            LOGGER.error("No data available")
            return False
        return attribute in self._data_dict.get("attributes", {})

    def bool_to_attr_value(self, b: bool) -> str:
        """Convert bool to attribute value"""
        return SETVAL_VALUE_ON if b else SETVAL_VALUE_OFF

    def attr_value_to_bool(self, val: str | None) -> bool | None:
        """Convert attribute value to bool"""
        return None if val is None else val == SETVAL_VALUE_ON


def _parse_reply_status(reply: str) -> str | None:
    """The status in the backend's reply to a command, if it has one."""
    if not reply:
        return None
    try:
        parsed = json.loads(reply)
    except ValueError:
        return None
    if not isinstance(parsed, dict) or "status" not in parsed:
        return None
    return str(parsed["status"])


def _changed_alerts(
    attrs: dict[str, Any], processed: dict[str, Any]
) -> list[ApplianceAlert]:
    """The alert attributes in attrs, with their decoded and previous values.

    A full resync repeats unchanged values; those are left out by comparing
    with the previous values the backend sends along.
    """
    previous = processed.get("previousValueMap") or {}
    alerts: list[ApplianceAlert] = []
    for attr, val in attrs.items():
        if not is_alert_attribute(attr):
            continue
        if attr in previous and str(previous[attr]) == str(val):
            continue
        decoded = processed.get(attr)
        alerts.append(
            ApplianceAlert(
                attribute=attr,
                value=str(val),
                decoded=None if decoded is None else str(decoded),
                previous=None if attr not in previous else str(previous[attr]),
            )
        )
    return alerts
