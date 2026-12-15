import asyncio
import json
import logging
from typing import Any, override

import aiohttp

from ..appliance import Appliance as BaseAppliance
from ..auth import Auth
from ..backendselector import BackendSelector
from ..types import ApplianceInfo

LOGGER = logging.getLogger(__name__)

REQUEST_RETRY_COUNT = 3

# Status of a command reply from the backend: "00" when the appliance ran
# it, "02" ("Negative acknowlegment received") when it refused it, e.g.
# because Remote Control is off.
COMMAND_STATUS_OK = "00"

ATTR_ONLINE = "Online"

SETVAL_VALUE_OFF = "0"
SETVAL_VALUE_ON = "1"


class Appliance(BaseAppliance):
    """Whirlpool appliance class"""

    def __init__(
        self,
        backend_selector: BackendSelector,
        auth: Auth,
        session: aiohttp.ClientSession,
        appliance_info: ApplianceInfo,
    ):
        super().__init__(appliance_info)
        self._backend_selector = backend_selector
        self._auth = auth
        self._session = session

        self._data_dict: dict = {}
        self.last_command_reply: dict[str, Any] | None = None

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

    async def send_attributes(self, attributes: dict[str, str]) -> bool:
        """Send attributes to appliance api"""
        if not self._session:
            LOGGER.error("Session not started")
            return False

        LOGGER.info("Sending attributes: %s", attributes)

        self.last_command_reply = None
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
                        return self._command_accepted(attributes, reply)
                    elif r.status == 401:
                        await self._auth.do_auth()
                        continue
                    LOGGER.error("Sending attributes failed (%s)", r.status)
        return False

    def _command_accepted(self, attributes: dict[str, str], reply: str) -> bool:
        """Whether the appliance ran the command, from the backend's reply.

        The backend answers 200 also when the appliance refuses a command;
        the reply's status tells them apart. The reply is kept in
        last_command_reply so callers can tell the user why.
        """
        try:
            parsed = json.loads(reply) if reply else None
        except ValueError:
            parsed = None
        self.last_command_reply = parsed if isinstance(parsed, dict) else None
        if self.last_command_reply is None or "status" not in self.last_command_reply:
            return True
        if str(self.last_command_reply["status"]) == COMMAND_STATUS_OK:
            return True
        LOGGER.warning(
            "%s refused attributes %s: %s (status %s)",
            self.said,
            attributes,
            self.last_command_reply.get("message"),
            self.last_command_reply["status"],
        )
        return False

    @override
    def get_online(self) -> bool | None:
        """Get online state for appliance"""
        return self.attr_value_to_bool(self._get_attribute(ATTR_ONLINE))

    @override
    def get_raw_data(self) -> dict[str, Any] | None:
        """Return the raw data dict for the appliance."""
        return self._data_dict if self._data_dict else None

    def update_attributes(self, attrs: dict[str, Any], timestamp: int):
        for attr, val in attrs.items():
            if self.has_attribute(attr):
                self._set_attribute(attr, str(val), timestamp)

        for callback in self._attr_changed:
            callback()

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
