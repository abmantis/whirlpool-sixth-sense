"""Capabilities of HTTP API appliances, read from their data model (DDM).

The official app loads each appliance's data model from the web API.
"""

import asyncio
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from ..auth import Auth
from ..backendselector import BackendSelector
from ..oven import Cavity, CookMode

LOGGER = logging.getLogger(__name__)

DATA_MODEL_DOWNLOAD_RETRIES = 3
# Seconds. Downloads happen while connecting, so keep a slow backend from
# holding up startup for long.
DATA_MODEL_DOWNLOAD_TIMEOUT = 10

OVEN_CAVITY_PREFIX_MAP = {
    Cavity.Upper: "OvenUpperCavity",
    Cavity.Lower: "OvenLowerCavity",
}
OVEN_ATTR_POSTFIX_COOK_MODE = "CycleSetCommonMode"


@dataclass(frozen=True)
class AirconCapabilityProfile:
    pass


@dataclass(frozen=True)
class DryerCapabilityProfile:
    pass


@dataclass(frozen=True)
class WasherCapabilityProfile:
    pass


@dataclass(frozen=True)
class MicrowaveCapabilityProfile:
    pass


@dataclass(frozen=True)
class RefrigeratorCapabilityProfile:
    pass


@dataclass(frozen=True)
class OvenCapabilityProfile:
    """The capabilities the Oven class currently uses.

    `cook_modes` only has the cavities whose cook modes the data model
    describes in a way this library understands; for any other cavity the
    supported modes are unknown. `cavities` is empty when the data model names
    no oven cavity, which means the cavities are unknown.
    """

    cavities: frozenset[Cavity] = frozenset()
    cook_modes: dict[Cavity, frozenset[CookMode]] = field(default_factory=dict)


type CapabilityProfile = (
    AirconCapabilityProfile
    | DryerCapabilityProfile
    | WasherCapabilityProfile
    | MicrowaveCapabilityProfile
    | RefrigeratorCapabilityProfile
    | OvenCapabilityProfile
)


async def download_data_models(
    session: aiohttp.ClientSession,
    backend_selector: BackendSelector,
    auth: Auth,
    saids: list[str],
) -> dict[str, dict[str, Any]]:
    """Download the data models of appliances, keyed by SAID.

    Appliances whose data model isn't in the response are left out, and an
    empty dict is returned if the download fails.
    """
    for attempt in range(DATA_MODEL_DOWNLOAD_RETRIES):
        try:
            async with asyncio.timeout(DATA_MODEL_DOWNLOAD_TIMEOUT):
                async with session.post(
                    backend_selector.device_data_model_url,
                    json={"saIdList": saids},
                    headers=auth.create_headers(),
                ) as r:
                    if r.status == 401:
                        LOGGER.debug("Data model download unauthorized. Doing reauth")
                        await auth.do_auth()
                        continue
                    if r.status != 200:
                        LOGGER.debug(
                            "Data model download attempt %d failed (%s)",
                            attempt + 1,
                            r.status,
                        )
                        continue
                    data = json.loads(await r.text())
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            LOGGER.debug("Data model download attempt %d failed: %s", attempt + 1, e)
            continue
        if not isinstance(data, dict):
            LOGGER.debug("Unexpected data model response: %s", type(data))
            return {}
        return {said: data[said] for said in saids if isinstance(data.get(said), dict)}
    return {}


def _find_oven_cavity_cycle_values(node: Any, attribute: str) -> set[str]:
    """Collect the values the leaves of a SetCycle tree set on `attribute`."""
    values: set[str] = set()
    if not isinstance(node, dict):
        return values
    attributes = node.get("Attributes")
    if "Name" in node and isinstance(attributes, dict):
        cycle_values = attributes.get(attribute)
        if isinstance(cycle_values, list):
            values.update(str(v) for v in cycle_values)
        return values
    for child in node.values():
        values |= _find_oven_cavity_cycle_values(child, attribute)
    return values


def _entries(section: Any, key: str) -> Iterator[dict[str, Any]]:
    entries = section.get(key) if isinstance(section, dict) else None
    if isinstance(entries, list):
        yield from (entry for entry in entries if isinstance(entry, dict))


def cavity_names(data_model: dict[str, Any]) -> Iterator[str]:
    for entry in _entries(data_model.get("personality"), "capability"):
        capability = entry.get("Capability")
        if isinstance(capability, dict):
            yield from capability


def parse_oven_capability_profile(data_model: dict[str, Any]) -> OvenCapabilityProfile:
    """Extract oven capabilities from a data model.

    Each cavity's SetCycle tree lists the cycles the app offers. Each leaf
    has a Name and the Attributes it sets, such as
    {"OvenUpperCavity_CycleSetCommonMode": ["CommonModeBake"]}.
    """
    enum_values: dict[str, dict[str, str]] = {}
    for attribute in _entries(data_model.get("dataModel"), "attributes"):
        name = attribute.get("M2MAttributeName")
        if not isinstance(name, str):
            continue
        values = attribute.get("EnumValues")
        if name.endswith("_" + OVEN_ATTR_POSTFIX_COOK_MODE) and isinstance(
            values, dict
        ):
            # EnumValues maps raw values to names, e.g. {"2": "CommonModeBake"}
            enum_values[name] = {v: k for k, v in values.items() if isinstance(v, str)}

    cook_modes: dict[Cavity, frozenset[CookMode]] = {}
    for cavity, prefix in OVEN_CAVITY_PREFIX_MAP.items():
        mode_attribute = prefix + "_" + OVEN_ATTR_POSTFIX_COOK_MODE
        names: set[str] = set()
        for entry in _entries(data_model.get("personality"), "capability"):
            capability = entry.get("Capability")
            if not isinstance(capability, dict):
                continue
            cavity_capability = capability.get(prefix)
            if isinstance(cavity_capability, dict):
                names |= _find_oven_cavity_cycle_values(
                    cavity_capability.get("SetCycle"), mode_attribute
                )
        if not names or mode_attribute not in enum_values:
            # Cavity absent, or described in a way we don't understand: unknown
            continue
        raw_values = {enum_values[mode_attribute].get(name) for name in names}
        modes = frozenset(
            mode
            for mode in CookMode
            if mode is not CookMode.Standby and str(mode.value) in raw_values
        )
        if modes:
            # An empty set would mean "no cook mode at all"; treat it as unknown
            cook_modes[cavity] = modes
    names_in_model = set(cavity_names(data_model))
    cavities = frozenset(
        cavity
        for cavity, prefix in OVEN_CAVITY_PREFIX_MAP.items()
        if prefix in names_in_model
    )
    return OvenCapabilityProfile(cavities=cavities, cook_modes=cook_modes)
