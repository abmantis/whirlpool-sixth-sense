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
from ..microwave import HoodFanSpeed, HoodLightLevel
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
MICROWAVE_CAVITY = "MwoCavity"

ATTR_HOOD_FAN_SPEED = "Hood_OperationSetExhaustFanSpeed"
ATTR_HOOD_LIGHT = "Hood_OperationSetSurfaceLight"

# Keyed by the names in the data model's EnumValues
HOOD_FAN_SPEED_NAMES = {
    "Off": HoodFanSpeed.Off,
    "Low": HoodFanSpeed.Low,
    "Medium": HoodFanSpeed.Medium,
    "MediumHigh": HoodFanSpeed.MediumHigh,
    "High": HoodFanSpeed.High,
}
HOOD_LIGHT_LEVEL_NAMES = {
    "Off": HoodLightLevel.Off,
    "Low": HoodLightLevel.Low,
    "Medium": HoodLightLevel.Medium,
    "High": HoodLightLevel.High,
}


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
class CycleParameter:
    """A value a cycle takes when it is started, as the data model gives it.

    Values are raw attribute values, as sent to the appliance: temperatures
    in tenths of a degree Celsius, times in seconds. A parameter either has
    a range (`minimum`, `maximum`, `step`) or a list of allowed `values`.
    """

    attribute: str
    required: bool
    default: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    values: tuple[str, ...] = ()
    # Names the data model gives the allowed values, e.g. {"5": "BroilLevelHigh"}
    labels: dict[str, str] = field(default_factory=dict)
    # Whether the values are temperatures, in tenths of a degree Celsius
    temperature: bool = False
    # The unit the app shows a range in, e.g. "grams", when the model says
    display_unit: str | None = None


@dataclass(frozen=True)
class Cycle:
    """A cycle the official app offers for a cavity, read from the data model.

    Starting it sets `attributes` and `fixed` to the raw values given, plus
    the `parameters` the user chooses (all the required ones).
    `preconditions` are attribute states the appliance needs first, e.g.
    {"Mwo_CycleStatusLimitedCycle": True} for a cycle that a microwave
    refuses until its door is opened and closed.
    """

    key: str
    name: str
    # Menu path in the app, e.g. ("eMEAManualFunctions", "modeCatEMEABIOCOOK4")
    category: tuple[str, ...]
    attributes: dict[str, str]
    parameters: dict[str, CycleParameter] = field(default_factory=dict)
    fixed: dict[str, str] = field(default_factory=dict)
    preconditions: dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True)
class MicrowaveCapabilityProfile:
    """The capabilities the Microwave class currently uses.

    The hood dicts are keyed by raw attribute value, and are empty when the
    microwave has no such hood control. `cycles` are the ones the data model
    lists for the microwave cavity.
    """

    hood_fan_speeds: dict[str, HoodFanSpeed] = field(default_factory=dict)
    hood_light_levels: dict[str, HoodLightLevel] = field(default_factory=dict)
    cycles: tuple[Cycle, ...] = ()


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
    cycles: dict[Cavity, tuple[Cycle, ...]] = field(default_factory=dict)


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
    cycles = {
        cavity: found
        for cavity, prefix in OVEN_CAVITY_PREFIX_MAP.items()
        if (found := parse_cycles(data_model, prefix))
    }
    return OvenCapabilityProfile(
        cavities=cavities, cook_modes=cook_modes, cycles=cycles
    )


def _enum_values(data_model: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Raw value by name for each enum attribute, e.g. {"Mwo_ModeSetCook":
    {"Idle": "0", "Manual": "1"}}."""
    enums: dict[str, dict[str, str]] = {}
    for attribute in _entries(data_model.get("dataModel"), "attributes"):
        name = attribute.get("M2MAttributeName")
        values = attribute.get("EnumValues")
        if isinstance(name, str) and isinstance(values, dict):
            enums[name] = {str(v): str(k) for k, v in values.items()}
    return enums


def _raw(value: Any, attribute: str, enums: dict[str, dict[str, str]]) -> str:
    """The raw attribute value for a value the data model gives by name."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return enums.get(attribute, {}).get(str(value), str(value))


def _number(value: Any) -> float:
    """A number from the data model, as an int when it is a whole one."""
    if isinstance(value, bool):
        raise TypeError(value)
    number = float(value)
    return int(number) if number.is_integer() else number


def _parse_parameter(
    attribute: str,
    spec: Any,
    required: bool,
    enums: dict[str, dict[str, str]],
) -> CycleParameter | None:
    if not isinstance(spec, dict):
        return None
    default = spec.get("Default")
    if isinstance(default, dict):  # Map defaults are {"Value": ..., "Display": ...}
        default = default.get("Value")
    raw_default = None if default is None else _raw(default, attribute, enums)
    for key, temperature in (("TempRange", True), ("Range", False)):
        bounds = spec.get(key)
        if not isinstance(bounds, dict):
            continue
        try:
            minimum = _number(bounds["Min"])
            maximum = _number(bounds["Max"])
            # Temperature limits are in tenths of a degree, the step in degrees
            step = (
                _number(bounds.get("StepC", 1)) * 10
                if temperature
                else _number(bounds.get("Step", 1))
            )
        except KeyError, TypeError, ValueError:
            return None
        if isinstance(bounds.get("Default"), (int, float)):
            raw_default = _raw(bounds["Default"], attribute, enums)
        unit = bounds.get("Display_Units")
        return CycleParameter(
            attribute=attribute,
            required=required,
            default=raw_default,
            minimum=minimum,
            maximum=maximum,
            step=step or 1,
            temperature=temperature,
            display_unit=unit if isinstance(unit, str) else None,
        )
    labels: dict[str, str] = {}
    if isinstance(spec.get("List"), list):
        values = [_raw(v, attribute, enums) for v in spec["List"]]
    elif isinstance(spec.get("Enumeration"), list):
        values = []
        for name in spec["Enumeration"]:
            raw = _raw(name, attribute, enums)
            values.append(raw)
            labels[raw] = str(name)
    elif isinstance(spec.get("Bool"), list):
        values = [_raw(bool(v), attribute, enums) for v in spec["Bool"]]
    elif isinstance(spec.get("Map"), list):
        values = []
        for entry in spec["Map"]:
            if isinstance(entry, dict) and "Value" in entry:
                raw = _raw(entry["Value"], attribute, enums)
                values.append(raw)
                labels[raw] = str(entry.get("Display", raw))
    else:
        return None
    return CycleParameter(
        attribute=attribute,
        required=required,
        default=raw_default,
        values=tuple(values),
        labels=labels,
    )


def _parse_cycle(
    key: str,
    leaf: dict[str, Any],
    category: tuple[str, ...],
    data: Any,
    enums: dict[str, dict[str, str]],
) -> Cycle | None:
    attributes: dict[str, str] = {}
    for attribute, values in leaf["Attributes"].items():
        if isinstance(values, list) and len(values) == 1:
            attributes[attribute] = _raw(values[0], attribute, enums)
    if not attributes:
        return None
    data = data if isinstance(data, dict) else {}
    parameters: dict[str, CycleParameter] = {}
    for section, required in (("Required", True), ("Optional", False)):
        specs = data.get(section)
        if not isinstance(specs, dict):
            continue
        for attribute, spec in specs.items():
            parameter = _parse_parameter(attribute, spec, required, enums)
            if parameter is not None:
                parameters[attribute] = parameter
    non_editable = data.get("NonEditable")
    fixed = (
        {a: _raw(v, a, enums) for a, v in non_editable.items()}
        if isinstance(non_editable, dict)
        else {}
    )
    precondition = data.get("Precondition")
    preconditions = (
        {a: bool(v) for a, v in precondition.items() if isinstance(v, bool)}
        if isinstance(precondition, dict)
        else {}
    )
    return Cycle(
        key=key,
        name=str(leaf["Name"]),
        category=category,
        attributes=attributes,
        parameters=parameters,
        fixed=fixed,
        preconditions=preconditions,
    )


def _collect_cycles(
    node: Any,
    category: tuple[str, ...],
    data: dict[str, Any],
    enums: dict[str, dict[str, str]],
    cycles: list[Cycle],
) -> None:
    """Add the cycles under a SetCycle node to `cycles`, depth first."""
    if not isinstance(node, dict):
        return
    for key, child in node.items():
        if not isinstance(child, dict):
            continue
        if "Name" in child and isinstance(child.get("Attributes"), dict):
            cycle = _parse_cycle(key, child, category, data.get(key), enums)
            if cycle is not None:
                cycles.append(cycle)
        else:
            _collect_cycles(child, (*category, key), data, enums, cycles)


def parse_cycles(data_model: dict[str, Any], cavity: str) -> tuple[Cycle, ...]:
    """The cycles a data model lists for a cavity, e.g. "OvenUpperCavity".

    Each leaf of the cavity's SetCycle tree is a cycle: its Name and the
    Attributes that select it, by enum name. CapabilityData, keyed like the
    leaf, says which values the cycle takes. Leaves that don't select a
    single value per attribute are left out.
    """
    enums = _enum_values(data_model)
    cycles: list[Cycle] = []
    for entry in _entries(data_model.get("personality"), "capability"):
        capability = entry.get("Capability")
        if not isinstance(capability, dict):
            continue
        cavity_capability = capability.get(cavity)
        if not isinstance(cavity_capability, dict):
            continue
        data = cavity_capability.get("CapabilityData")
        _collect_cycles(
            cavity_capability.get("SetCycle"),
            (),
            data if isinstance(data, dict) else {},
            enums,
            cycles,
        )
    return tuple(cycles)


def _visible_features(data_model: dict[str, Any]) -> set[str]:
    """Names of the features the app shows, from any section."""
    names: set[str] = set()
    for entry in _entries(data_model.get("personality"), "capability"):
        sections = entry.get("Features")
        if not isinstance(sections, dict):
            continue
        for section in sections.values():
            if isinstance(section, dict):
                names.update(
                    name
                    for name, feature in section.items()
                    if isinstance(feature, dict) and feature.get("Visible") is True
                )
    return names


def _attribute_enum_values(
    data_model: dict[str, Any], attribute: str
) -> dict[str, str]:
    """Raw values of an attribute and their names, e.g. {"2": "Low"}."""
    for entry in _entries(data_model.get("dataModel"), "attributes"):
        values = entry.get("EnumValues")
        if entry.get("M2MAttributeName") == attribute and isinstance(values, dict):
            return {raw: name for raw, name in values.items() if isinstance(name, str)}
    return {}


def parse_microwave_capability_profile(
    data_model: dict[str, Any],
) -> MicrowaveCapabilityProfile:
    """Extract microwave capabilities from a data model.

    The hood attributes alone don't mean there is a hood, so a hood control also
    has to be listed as a visible feature.
    """
    features = _visible_features(data_model)
    fan_speeds: dict[str, HoodFanSpeed] = {}
    light_levels: dict[str, HoodLightLevel] = {}
    if "HoodFan" in features:
        fan_speeds = {
            raw: HOOD_FAN_SPEED_NAMES[name]
            for raw, name in _attribute_enum_values(
                data_model, ATTR_HOOD_FAN_SPEED
            ).items()
            if name in HOOD_FAN_SPEED_NAMES
        }
    if "HoodLight" in features:
        light_levels = {
            raw: HOOD_LIGHT_LEVEL_NAMES[name]
            for raw, name in _attribute_enum_values(data_model, ATTR_HOOD_LIGHT).items()
            if name in HOOD_LIGHT_LEVEL_NAMES
        }
    return MicrowaveCapabilityProfile(
        hood_fan_speeds=fan_speeds,
        hood_light_levels=light_levels,
        cycles=parse_cycles(data_model, MICROWAVE_CAVITY),
    )
