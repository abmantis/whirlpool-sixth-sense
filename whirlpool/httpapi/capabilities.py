"""Capabilities of HTTP API appliances, read from their data model (DDM).

The official app loads each appliance's data model from the web api. For ovens,
it describes per cavity the cycles the app offers, as a "SetCycle" tree whose
leaves each have a "Name" and the "Attributes" they set, e.g.
{"OvenUpperCavity_CycleSetCommonMode": ["CommonModeBake"]}. The data model's
attribute list maps those names to raw values ("EnumValues").
"""

import asyncio
import json
import logging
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

CAVITY_PREFIX_MAP = {Cavity.Upper: "OvenUpperCavity", Cavity.Lower: "OvenLowerCavity"}
ATTR_POSTFIX_COOK_MODE = "CycleSetCommonMode"


@dataclass(frozen=True)
class OvenCapabilityProfile:
    """The capabilities the Oven class currently uses.

    `cook_modes` only has the cavities whose cook modes the data model
    describes in a way this library understands; for any other cavity the
    supported modes are unknown.
    """

    cook_modes: dict[Cavity, frozenset[CookMode]] = field(default_factory=dict)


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


def _find_cycle_values(node: Any, attribute: str) -> set[str]:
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
        values |= _find_cycle_values(child, attribute)
    return values


def parse_oven_capability_profile(data_model: dict[str, Any]) -> OvenCapabilityProfile:
    """Extract the oven-relevant capabilities from a data model."""
    enum_values: dict[str, dict[str, str]] = {}
    for attribute in data_model.get("dataModel", {}).get("attributes", []):
        name = attribute.get("M2MAttributeName")
        values = attribute.get("EnumValues")
        if isinstance(name, str) and isinstance(values, dict):
            # EnumValues maps raw values to names, e.g. {"2": "CommonModeBake"}
            enum_values[name] = {v: k for k, v in values.items()}

    capabilities = data_model.get("personality", {}).get("capability", [])
    cook_modes: dict[Cavity, frozenset[CookMode]] = {}
    for cavity, prefix in CAVITY_PREFIX_MAP.items():
        attribute = prefix + "_" + ATTR_POSTFIX_COOK_MODE
        names: set[str] = set()
        for capability in capabilities:
            cavity_capability = capability.get("Capability", {}).get(prefix)
            if isinstance(cavity_capability, dict):
                names |= _find_cycle_values(
                    cavity_capability.get("SetCycle"), attribute
                )
        if not names or attribute not in enum_values:
            # Cavity absent, or described in a way we don't understand: unknown
            continue
        raw_values = {enum_values[attribute].get(name) for name in names}
        modes = frozenset(
            mode
            for mode in CookMode
            if mode is not CookMode.Standby and str(mode.value) in raw_values
        )
        if modes:
            # An empty set would mean "no cook mode at all"; treat it as unknown
            cook_modes[cavity] = modes
    return OvenCapabilityProfile(cook_modes=cook_modes)
