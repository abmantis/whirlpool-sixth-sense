import logging
from collections.abc import Callable, Sequence
from typing import Any

import aiohttp

from .aircon import Aircon
from .appliance import Appliance
from .auth import Auth
from .awsiot.appliancesmanager import AppliancesManager as AwsAppliancesManager
from .backendselector import BackendSelector
from .dryer import Dryer
from .httpapi.appliancesmanager import AppliancesManager as HttpAppliancesManager
from .microwave import Microwave
from .oven import Oven
from .refrigerator import Refrigerator
from .washer import Washer

LOGGER = logging.getLogger(__name__)


class AppliancesManager:
    def __init__(
        self,
        backend_selector: BackendSelector,
        auth: Auth,
        session: aiohttp.ClientSession,
    ):
        self._http_appliances_manager = HttpAppliancesManager(
            backend_selector, auth, session, self._update_appliances
        )
        self._aws_appliances_manager = AwsAppliancesManager(
            auth, session, self._update_appliances
        )

    # TODO: use cached_property
    @property
    def aircons(self) -> Sequence[Aircon]:
        return (
            self._http_appliances_manager.aircons + self._aws_appliances_manager.aircons
        )

    # TODO: use cached_property
    @property
    def dryers(self) -> Sequence[Dryer]:
        return (
            self._http_appliances_manager.dryers + self._aws_appliances_manager.dryers
        )

    # TODO: use cached_property
    @property
    def washers(self) -> Sequence[Washer]:
        return (
            self._http_appliances_manager.washers + self._aws_appliances_manager.washers
        )

    # TODO: use cached_property
    @property
    def ovens(self) -> Sequence[Oven]:
        return self._http_appliances_manager.ovens + self._aws_appliances_manager.ovens

    # TODO: use cached_property
    @property
    def microwaves(self) -> Sequence[Microwave]:
        return (
            self._http_appliances_manager.microwaves
            + self._aws_appliances_manager.microwaves
        )

    # TODO: use cached_property
    @property
    def refrigerators(self) -> Sequence[Refrigerator]:
        return (
            self._http_appliances_manager.refrigerators
            + self._aws_appliances_manager.refrigerators
        )

    # TODO: use cached_property
    @property
    def unsupported_appliances(self) -> Sequence[Appliance]:
        return (
            self._http_appliances_manager.unsupported_appliances
            + self._aws_appliances_manager.unsupported_appliances
        )

    def register_message_callback(
        self, callback: Callable[[dict[str, Any]], None]
    ) -> None:
        """Receive every message from the HTTP appliances' event socket."""
        self._http_appliances_manager.register_message_callback(callback)

    def unregister_message_callback(
        self, callback: Callable[[dict[str, Any]], None]
    ) -> None:
        self._http_appliances_manager.unregister_message_callback(callback)

    def _update_appliances(self) -> None:
        # TODO: invalidate cached properties

        # Invalidate cached properties
        # self.__dict__.pop("aircons", None)
        pass

    async def connect(self):
        """Connect to APIs"""
        if not await self._http_appliances_manager.connect():
            return False
        if not await self._aws_appliances_manager.connect():
            LOGGER.info("No AWS IoT connection. This is expected on some accounts.")
        return True

    async def disconnect(self):
        """Disconnect from APIs"""
        await self._http_appliances_manager.disconnect()
        await self._aws_appliances_manager.disconnect()
