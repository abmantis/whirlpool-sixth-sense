import asyncio
import json
import logging
from collections.abc import Callable
from contextlib import suppress
from functools import cached_property
from typing import Any

import aiohttp

from ..auth import Auth
from ..backendselector import BackendSelector
from ..eventsocket import EventSocket
from ..types import ApplianceInfo
from .aircon import Aircon
from .appliance import Appliance
from .capabilities import (
    CapabilityProfile,
    cavity_names,
    download_data_models,
    parse_oven_capability_profile,
)
from .dryer import Dryer
from .microwave import Microwave
from .oven import Oven
from .refrigerator import Refrigerator
from .washer import Washer

LOGGER = logging.getLogger(__name__)

type ProfileParser = Callable[[dict[str, Any]], CapabilityProfile | None]

# The backend stops sending an appliance's events over the websocket about 30
# minutes after the last REST data fetch for that appliance, so periodically
# fetch data for every appliance to keep their events flowing.
KEEPALIVE_INTERVAL_SECONDS = 10 * 60

# Android's DDM CavityEntity also defines "Common", shared by all appliance types.
_CAVITY_TYPES: dict[str, type[Appliance]] = {
    "AirConditionerCavity": Aircon,
    # "DishCavity": Dishwasher,
    "DryCavity": Dryer,
    "WashCavity": Washer,
    # "ComboCavity": WasherDryer,
    "MwoCavity": Microwave,
    "OvenUpperCavity": Oven,
    "OvenLowerCavity": Oven,
    # "Cooktop": Cooktop,
    "RefrigeratorCavity": Refrigerator,
    # "FreezerCavity": Freezer,
    # "IceboxCavity": Icebox,
    # Refrigeration zones and drawers have no standalone controller:
    # "UpperZone", "LowerZone", "Zone4Cavity", "DeliDrawerCavity",
    # "PantryCavity", "CrisperDrawerCavity".
}


def _detect_appliance_type(data_model: dict[str, Any]) -> type[Appliance] | None:
    # Multiple cavities can belong to one type, but we only expose one class per SAID.
    matches = {
        _CAVITY_TYPES[name]
        for name in cavity_names(data_model)
        if name in _CAVITY_TYPES
    }
    return matches.pop() if len(matches) == 1 else None


class AppliancesManager:
    def __init__(
        self,
        backend_selector: BackendSelector,
        auth: Auth,
        session: aiohttp.ClientSession,
        appliances_update_callback: Callable[[], None],
    ):
        self._backend_selector = backend_selector
        self._auth = auth
        self._session: aiohttp.ClientSession = session
        self._event_socket: EventSocket | None = None
        self._keepalive_task: asyncio.Task[None] | None = None
        self._aircons: dict[str, Any] = {}
        self._dryers: dict[str, Any] = {}
        self._washers: dict[str, Any] = {}
        self._ovens: dict[str, Any] = {}
        self._microwaves: dict[str, Any] = {}
        self._refrigerators: dict[str, Any] = {}
        self._unsupported_appliances: dict[str, Any] = {}

    @cached_property
    def all_appliances(self) -> dict[str, Appliance]:
        return {
            **self._aircons,
            **self._dryers,
            **self._washers,
            **self._ovens,
            **self._microwaves,
            **self._refrigerators,
            **self._unsupported_appliances,
        }

    @property
    def aircons(self) -> list[Aircon]:
        return list(self._aircons.values())

    @property
    def dryers(self) -> list[Dryer]:
        return list(self._dryers.values())

    @property
    def washers(self) -> list[Washer]:
        return list(self._washers.values())

    @property
    def ovens(self) -> list[Oven]:
        return list(self._ovens.values())

    @property
    def microwaves(self) -> list[Microwave]:
        return list(self._microwaves.values())

    @property
    def refrigerators(self) -> list[Refrigerator]:
        return list(self._refrigerators.values())

    @property
    def unsupported_appliances(self) -> list[Appliance]:
        return list(self._unsupported_appliances.values())

    def _add_appliance(
        self,
        appliance: dict[str, Any],
        data_model: dict[str, Any] | None = None,
    ) -> None:
        appliance_data = ApplianceInfo(
            said=appliance["SAID"],
            name=appliance["APPLIANCE_NAME"],
            category=appliance["CATEGORY_NAME"],
            model_number=appliance.get("MODEL_NO", ""),
            serial_number=appliance.get("SERIAL", ""),
            raw_info=appliance,
        )

        LOGGER.debug("Adding appliance %s", appliance_data)
        cls = _detect_appliance_type(data_model) if data_model else None
        if cls is None:
            model = appliance["DATA_MODEL_KEY"].lower()
            LOGGER.debug("Falling back to model name for %s", appliance_data.said)
            cls = self._type_from_model_name(model)
        elif data_model is not None:
            LOGGER.debug(
                "Detected %s for %s from data model %s",
                cls.__name__,
                appliance_data.said,
                data_model.get("_id"),
            )

        groups: dict[type[Appliance], tuple[dict[str, Any], ProfileParser]] = {
            Aircon: (self._aircons, lambda _: None),
            Dryer: (self._dryers, lambda _: None),
            Washer: (self._washers, lambda _: None),
            Microwave: (self._microwaves, lambda _: None),
            Oven: (self._ovens, parse_oven_capability_profile),
            Refrigerator: (self._refrigerators, lambda _: None),
            Appliance: (self._unsupported_appliances, lambda _: None),
        }
        # A reconnect may identify a previously unsupported or misclassified
        # appliance, so we need to remove it before adding it again.
        for group, _ in groups.values():
            group.pop(appliance_data.said, None)
        group, parser = groups[cls]
        group[appliance_data.said] = cls(
            self._backend_selector,
            self._auth,
            self._session,
            appliance_data,
            capability_profile=parser(data_model) if data_model is not None else None,
        )

        # Invalidate the cached property
        self.__dict__.pop("all_appliances", None)

    @staticmethod
    def _type_from_model_name(data_model: str) -> type[Appliance]:
        """Temporary fallback until capability detection has been field-tested."""
        oven_models = [
            "cooking_minerva",
            "cooking_vsi",
            "cooking_u2",
            "ddm_cooking_bio_std_tourmaline_v2",
            "ddm_cooking_bio_self_clean_tourmaline_v1",
            "ddm_cooking_bio_self_clean_tourmaline_v2",
            "ddm_cooking_bio_g3evo_pyro_bk_v1",
            "ddm_cooking_bio_self_clean_meat_probe_tourmaline_v1",
            "ddm_cooking_bio_self_clean_meat_probe_tourmaline_bk_v1",
            "ddm_cooking_bio_self_clean_steam_tourmaline_v2",  # <-- W9 Ovens
            "ddm_cooking_bio_std_meat_probe_indigo_v2",
            "ddm_cooking_bio_std_meat_probe_indigo_bk_v2",
            "ddm_cooking_bio_self_clean_meat_probe_indigo_v2",
            "ddm_cooking_ka_trs_bio_single_v1",
            "ddm_cooking_whr_trs_bio_single_v1",
            "ddm_cooking_vesta_v1",  # <-- US freestanding ranges (WFE975H0HZ)
        ]
        # Built-in microwaves whose data model lacks "_mwo_" but which report
        # the same Mwo_* attributes
        microwave_models = [
            "ddm_cooking_bi_midi_steam_tourmaline_v1",
            "ddm_cooking_bi_midi_steam_tourmaline_v2",
        ]

        if "airconditioner" in data_model:
            return Aircon
        if "dryer" in data_model:
            return Dryer
        if "washer" in data_model:
            return Washer
        if "_mwo_" in data_model or any(
            model in data_model for model in microwave_models
        ):
            return Microwave
        if any(model in data_model for model in oven_models):
            return Oven
        if "ddm_ted_refrigerator_v12" in data_model:
            return Refrigerator
        LOGGER.warning("Unsupported appliance data model %s", data_model)
        return Appliance

    async def _get_owned_appliances(
        self, account_id: str
    ) -> list[dict[str, Any]] | None:
        async with self._session.get(
            self._backend_selector.get_owned_appliances_url(account_id),
            headers=self._auth.create_headers(),
        ) as r:
            if r.status != 200:
                LOGGER.error("Failed to get appliances: %s", r.status)
                return None

            data = await r.json()
            LOGGER.debug("Owned appliances data: %s", data)
            locations: dict[str, Any] = data[account_id]
            return [
                appliance
                for location in locations.values()
                for appliance in [
                    *location["legacyAppliance"],
                    *location["tsAppliance"],
                ]
            ]

    async def _get_shared_appliances(self) -> list[dict[str, Any]] | None:
        headers = self._auth.create_headers()
        headers["WP-CLIENT-BRAND"] = self._backend_selector.brand.name

        async with self._session.get(
            self._backend_selector.shared_appliances_url, headers=headers
        ) as r:
            if r.status != 200:
                LOGGER.warning(
                    "Failed to get shared appliances: %s. Not all regions/brands"
                    " support sharing, so this can be ignored for those.",
                    r.status,
                )
                return None

            data = await r.json()
            locations: list[dict[str, Any]] = data["sharedAppliances"]
            return [
                appliance
                for location in locations
                for appliance in location["appliances"]
            ]

    async def _fetch_appliances(self) -> bool:
        account_id = await self._auth.get_account_id()
        if not account_id:
            return False

        owned = await self._get_owned_appliances(account_id)
        shared = await self._get_shared_appliances()
        if owned is None and shared is None:
            return False

        saids = {a["SAID"]: a for a in (owned or []) + (shared or [])}
        if not saids:
            return True
        data_models = await download_data_models(
            self._session, self._backend_selector, self._auth, list(saids)
        )
        if not data_models:
            LOGGER.warning("No appliance data models returned; using model names")
        for said, appliance in saids.items():
            self._add_appliance(appliance, data_models.get(said))
        return True

    async def _fetch_all_data(self):
        for appliance in self.all_appliances.values():
            await appliance.fetch_data()

    async def connect(self) -> bool:
        """Connect to appliance event listener"""
        if not await self._fetch_appliances():
            LOGGER.error("Failed to fetch appliances")
            return False

        if not self.all_appliances:
            LOGGER.info("No appliances found")
            return True

        await self.start_event_listener()
        return True

    async def disconnect(self):
        """Disconnect from appliance event listener"""
        await self.stop_event_listener()

    async def start_event_listener(self):
        """Start the appliance event listener"""
        await self._fetch_all_data()
        if self._event_socket is not None:
            LOGGER.warning("Event socket not None when starting event listener")

        self._event_socket = EventSocket(
            await self._getWebsocketUrl(),
            self._auth,
            list(self.all_appliances.keys()),
            self._event_socket_callback,
            self._fetch_all_data,
            self._session,
        )
        self._event_socket.start()

        if self._keepalive_task is None:
            self._keepalive_task = asyncio.get_event_loop().create_task(
                self._keepalive()
            )

    async def stop_event_listener(self):
        """Stop the appliance event listener"""
        if self._keepalive_task is not None:
            self._keepalive_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._keepalive_task
            self._keepalive_task = None

        if self._event_socket is None:
            LOGGER.warning("Event socket is None")
            return
        await self._event_socket.stop()
        self._event_socket = None

    async def _keepalive(self):
        """Periodically fetch data for every appliance to keep events flowing.

        The server stops forwarding an appliance's events about 30 minutes
        after the last data fetch for that same appliance; fetching another
        appliance on the account does not keep it alive.
        """
        while True:
            await asyncio.sleep(KEEPALIVE_INTERVAL_SECONDS)
            for appliance in list(self.all_appliances.values()):
                try:
                    await appliance.fetch_data()
                except Exception as ex:
                    LOGGER.warning(
                        "Keepalive fetch failed for %s: %s", appliance.said, ex
                    )

    def _event_socket_callback(self, msg: str):
        json_msg = json.loads(msg)
        said = json_msg["said"]
        app = self.all_appliances.get(said)
        if app is None:
            LOGGER.warning("Received message for unknown appliance %s", said)
            return
        app.update_attributes(json_msg["attributeMap"], json_msg["timestamp"])

    async def _getWebsocketUrl(self) -> str:
        DEFAULT_WS_URL = "wss://ws.emeaprod.aws.whrcloud.com/appliance/websocket"
        async with self._session.get(
            self._backend_selector.websocket_url, headers=self._auth.create_headers()
        ) as r:
            if r.status != 200:
                LOGGER.error("Failed to get websocket url: %s", r.status)
                return DEFAULT_WS_URL
            try:
                return json.loads(await r.text())["url"]
            except KeyError:
                LOGGER.exception("Failed to read websocket url")
                return DEFAULT_WS_URL
