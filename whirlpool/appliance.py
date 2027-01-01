import functools
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from .types import ApplianceAlert, ApplianceInfo, CommandResult, CommandStatus

LOGGER = logging.getLogger(__name__)


def gated_set(support_check, label):
    """Gate a setter behind a capability check."""

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(self, *args, **kwargs):
            if not support_check(self):
                LOGGER.warning("Model %s has no %s", self.said, label)
                return CommandResult(CommandStatus.FAILED)
            return await func(self, *args, **kwargs)

        return wrapper

    return decorator


def gated_get(support_check):
    """Return None from a getter when the capability check fails."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(self, *args, **kwargs):
            if not support_check(self):
                return None
            return func(self, *args, **kwargs)

        return wrapper

    return decorator


class Appliance(ABC):
    """Whirlpool appliance class"""

    def __init__(
        self,
        appliance_info: ApplianceInfo,
    ):
        self.appliance_info = appliance_info
        self._attr_changed: list[Callable] = []
        self._alert_callbacks: list[Callable[[list[ApplianceAlert]], None]] = []

    def __repr__(self):
        return f"<{self.__class__.__name__}> {self.said} | {self.name}"

    @property
    def said(self) -> str:
        """Return Appliance SAID"""
        return self.appliance_info.said

    @property
    def name(self) -> str:
        """Return Appliance name"""
        return self.appliance_info.name

    @abstractmethod
    async def fetch_data(self) -> bool:
        """Fetch appliance data from web api"""
        pass

    @abstractmethod
    def get_online(self) -> bool | None:
        """Get the online state of the appliance"""
        pass

    @abstractmethod
    def get_raw_data(self) -> dict[str, Any] | None:
        """Return the raw data dict for the appliance."""
        pass

    def register_attr_callback(self, update_callback: Callable):
        """Register state update callback."""
        self._attr_changed.append(update_callback)
        LOGGER.debug("Registered attr callback")

    def unregister_attr_callback(self, update_callback: Callable):
        """Unregister state update callback."""
        try:
            self._attr_changed.remove(update_callback)
            LOGGER.debug("Unregistered attr callback")
        except ValueError:
            LOGGER.error("Attr callback not found")

    def register_alert_callback(
        self, callback: Callable[[list[ApplianceAlert]], None]
    ) -> None:
        """Register a callback for the alerts and display messages that change.

        It receives the alerts one event changes, e.g. the oven's
        "PreheatComplete" notification or a fault code.
        """
        self._alert_callbacks.append(callback)

    def unregister_alert_callback(
        self, callback: Callable[[list[ApplianceAlert]], None]
    ) -> None:
        """Unregister an alert callback."""
        if callback in self._alert_callbacks:
            self._alert_callbacks.remove(callback)

    def _notify_alerts(self, alerts: list[ApplianceAlert]) -> None:
        if not alerts:
            return
        for callback in list(self._alert_callbacks):
            try:
                callback(alerts)
            except Exception:
                LOGGER.exception("Error in alert callback")
