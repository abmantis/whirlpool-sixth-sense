"""Cycles an appliance offers, as its data model describes them.

The HTTP API's data models list every cycle the official app can start and
the values each one takes; see httpapi.capabilities.parse_cycles.
"""

from dataclasses import dataclass, field

# Postfixes of the attributes the typed start parameters set, after the
# cavity prefix (e.g. "Mwo_" or "OvenUpperCavity_")
POSTFIX_COOK_TIME = "TimeSetCookTimeSet"
POSTFIX_DELAY_TIME = "TimeSetDelayTime"
POSTFIX_TARGET_TEMP = "CycleSetTargetTemp"
POSTFIX_PREHEAT = "CycleSetPreheatOn"
POSTFIX_POWER_WATTS = "CycleSetCookPowerWatts"
POSTFIX_BROIL_LEVEL = "CycleSetBroilLevel"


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

    def parameter(self, prefix: str, postfix: str) -> CycleParameter | None:
        """The parameter for an attribute, e.g. ("Mwo_", "CycleSetTargetTemp")."""
        return self.parameters.get(prefix + postfix)


def _text(value: int | None) -> str | None:
    return None if value is None else str(value)


def _check(parameter: CycleParameter, raw: str, what: str) -> None:
    """Raise ValueError if the parameter does not take the raw value."""
    if parameter.values:
        if raw not in parameter.values:
            raise ValueError(f"{what} must be one of {', '.join(parameter.values)}")
        return
    value = float(raw)
    lowest = parameter.minimum
    if lowest is not None and value < lowest:
        raise ValueError(f"{what} must be at least {lowest}")
    if parameter.maximum is not None and value > parameter.maximum:
        raise ValueError(f"{what} must be at most {parameter.maximum}")
    if parameter.step and (value - (lowest or 0)) % parameter.step:
        raise ValueError(f"{what} must be in steps of {parameter.step}")


def cycle_attributes(
    cycle: Cycle,
    prefix: str,
    *,
    duration_seconds: int | None = None,
    target_temp: float | None = None,
    power_watts: int | None = None,
    preheat: bool | None = None,
    delay_seconds: int | None = None,
    broil_level: str | None = None,
    current: dict[str, str] | None = None,
) -> dict[str, str]:
    """The attributes that start `cycle`, without the start operation.

    target_temp is in degrees Celsius. broil_level is a raw value or the name
    the data model gives it, e.g. "5" or "BroilLevelHigh". A value left out
    keeps the raw value it has in `current`, if any; otherwise a required one
    takes the data model's default. Raises ValueError for a value the cycle
    does not take.
    """
    attrs = dict(cycle.attributes)
    attrs.update(cycle.fixed)
    attrs.update(current or {})
    tenths = None if target_temp is None else round(target_temp * 10)
    given = {
        POSTFIX_COOK_TIME: _text(duration_seconds),
        POSTFIX_TARGET_TEMP: _text(tenths),
        POSTFIX_POWER_WATTS: _text(power_watts),
        POSTFIX_PREHEAT: None if preheat is None else ("1" if preheat else "0"),
        POSTFIX_DELAY_TIME: _text(delay_seconds),
        POSTFIX_BROIL_LEVEL: broil_level,
    }
    for postfix, raw in given.items():
        if raw is None:
            continue
        parameter = cycle.parameter(prefix, postfix)
        if parameter is None:
            if cycle.fixed.get(prefix + postfix) == raw:
                continue
            raise ValueError(f"{cycle.name} does not take {postfix}")
        if parameter.labels and raw not in parameter.values:
            raw = next((v for v, n in parameter.labels.items() if n == raw), raw)
        _check(parameter, raw, f"{cycle.name} {postfix}")
        attrs[parameter.attribute] = raw
    for parameter in cycle.parameters.values():
        if (
            parameter.required
            and parameter.attribute not in attrs
            and parameter.default is not None
        ):
            attrs[parameter.attribute] = parameter.default
    missing = [
        p.attribute
        for p in cycle.parameters.values()
        if p.required and p.attribute not in attrs
    ]
    if missing:
        raise ValueError(f"{cycle.name} needs {', '.join(missing)}")
    return attrs
