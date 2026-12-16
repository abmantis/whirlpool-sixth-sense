from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Brand(Enum):
    Whirlpool = 0
    Maytag = 1
    KitchenAid = 2
    Consul = 3


class Region(Enum):
    EU = 0
    US = 1


@dataclass
class ApplianceInfo:
    said: str
    name: str
    category: str
    model_number: str
    serial_number: str
    raw_info: dict[str, Any] = field(default_factory=dict, repr=False)


class CommandStatus(Enum):
    """How the appliance answered a command."""

    OK = "ok"
    """The appliance ran it."""
    REFUSED = "refused"
    """The appliance refused it, e.g. Remote Control is off or the value is
    out of range; the backend does not say why."""
    TIMEOUT = "timeout"
    """The appliance did not answer in time, e.g. it is offline."""
    FAILED = "failed"
    """The command did not reach the backend, or was not sent at all, e.g.
    because the appliance does not support it."""
    UNKNOWN = "unknown"
    """The backend answered with a status this library does not know."""


@dataclass(frozen=True, eq=False)
class CommandResult:
    """The outcome of a command; true when the appliance ran it.

    It compares equal to a bool as well, so code that checks the old bool
    return value keeps working.
    """

    status: CommandStatus

    def __bool__(self) -> bool:
        return self.status is CommandStatus.OK

    def __eq__(self, other: object) -> bool:
        if isinstance(other, CommandResult):
            return self.status is other.status
        if isinstance(other, bool):
            return bool(self) is other
        return NotImplemented

    def __hash__(self) -> int:
        return hash(bool(self))


@dataclass(frozen=True)
class ApplianceAlert:
    """An alert or display message from the appliance that just changed.

    ``value`` is the raw attribute value; ``decoded`` the name the backend
    gives it (e.g. "PreheatComplete"), when it sends one; ``previous`` the
    value before this change, when the backend sends it.
    """

    attribute: str
    value: str
    decoded: str | None = None
    previous: str | None = None
