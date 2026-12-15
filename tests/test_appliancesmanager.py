import asyncio
import json
from collections.abc import Sequence
from typing import Any
from unittest.mock import AsyncMock

import pytest
from aiointercept import aiointercept

from tests import ACCOUNT_ID
from tests.awsiot.mocks import MWO_SAID
from whirlpool.appliance import Appliance
from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.auth import Auth
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi import appliancesmanager as http_appliancesmanager


@pytest.mark.usefixtures("appliances_manager")
async def test_fetch_appliances_calls_owned_and_shared_methods(
    auth: Auth,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    headers = auth.create_headers()
    shared_headers = {**headers, "WP-CLIENT-BRAND": backend_selector.brand.name}

    aiointercept_mock.assert_called_with(
        backend_selector.get_owned_appliances_url(ACCOUNT_ID),
        "GET",
        headers=headers,
    )

    aiointercept_mock.assert_called_with(
        backend_selector.shared_appliances_url, "GET", headers=shared_headers
    )


async def test_appliances_from_both_backends_are_merged(
    appliances_manager: AppliancesManager,
):
    def saids(appliances: Sequence[Appliance]) -> list[str]:
        return [appliance.said for appliance in appliances]

    # HTTP API appliances
    assert saids(appliances_manager.aircons) == ["SAIDAIRCON1", "SAIDAIRCON2"]
    assert saids(appliances_manager.dryers) == ["SAIDDRYER1"]
    assert saids(appliances_manager.washers) == ["SAIDWASHER1"]
    assert saids(appliances_manager.ovens) == ["SAIDOVEN1", "SAIDOVEN2", "SAIDOVEN3"]
    assert saids(appliances_manager.refrigerators) == ["SAIDFRIDGE1", "SAIDFRIDGE2"]
    assert saids(appliances_manager.unsupported_appliances) == ["SAIDUNSUPPORTED1"]
    # Microwaves come from both backends: HTTP API first, then AWS IoT
    assert saids(appliances_manager.microwaves) == ["SAIDMWO1", MWO_SAID]


async def wait_all_fetched_again(
    mocks: dict[str, Any], counts_before: dict[str, int]
) -> None:
    """Wait until the keepalive has fetched every mocked appliance again."""
    async with asyncio.timeout(2):
        while any(
            mock.call_count <= counts_before[said] for said, mock in mocks.items()
        ):
            await asyncio.sleep(0.01)


async def test_keepalive_periodically_fetches_every_appliance(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(http_appliancesmanager, "KEEPALIVE_INTERVAL_SECONDS", 0.01)
    http_manager = appliances_manager._http_appliances_manager
    assert len(http_manager.all_appliances) > 1

    mocks = {
        said: aiointercept_mock.get(
            backend_selector.get_appliance_data_url(said), payload={}, repeat=True
        )
        for said in http_manager.all_appliances
    }

    # Restart the listener so the patched keepalive interval takes effect.
    await http_manager.stop_event_listener()
    await http_manager.start_event_listener()
    counts_after_start = {said: mock.call_count for said, mock in mocks.items()}

    await wait_all_fetched_again(mocks, counts_after_start)


async def test_keepalive_continues_after_failed_fetch(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(http_appliancesmanager, "KEEPALIVE_INTERVAL_SECONDS", 0.01)
    http_manager = appliances_manager._http_appliances_manager
    first = next(iter(http_manager.all_appliances.values()))

    mocks = {
        said: aiointercept_mock.get(
            backend_selector.get_appliance_data_url(said), payload={}, repeat=True
        )
        for said in http_manager.all_appliances
    }
    del mocks[first.said]

    await http_manager.stop_event_listener()
    await http_manager.start_event_listener()
    # Fail only the keepalive fetches, not the initial one done when starting
    monkeypatch.setattr(first, "fetch_data", AsyncMock(side_effect=TimeoutError))
    counts_after_start = {said: mock.call_count for said, mock in mocks.items()}

    await wait_all_fetched_again(mocks, counts_after_start)


async def test_keepalive_stops_with_event_listener(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(http_appliancesmanager, "KEEPALIVE_INTERVAL_SECONDS", 0.01)
    http_manager = appliances_manager._http_appliances_manager

    mocks = {
        said: aiointercept_mock.get(
            backend_selector.get_appliance_data_url(said), payload={}, repeat=True
        )
        for said in http_manager.all_appliances
    }
    kept_alive_mock = mocks[next(iter(http_manager.all_appliances))]

    await http_manager.stop_event_listener()
    await http_manager.start_event_listener()
    await http_manager.stop_event_listener()

    count_after_stop = kept_alive_mock.call_count
    await asyncio.sleep(0.05)
    assert kept_alive_mock.call_count == count_after_stop


async def test_vesta_range_is_added_as_oven(appliances_manager: AppliancesManager):
    # Freestanding US ranges (e.g. WFE975H0HZ) report the same OvenUpperCavity_*
    # and KitchenTimer* attributes as the ovens already supported.
    http_manager = appliances_manager._http_appliances_manager

    http_manager._add_appliance(
        {
            "SAID": "SAIDVESTA1",
            "APPLIANCE_NAME": "Range",
            "CATEGORY_NAME": "Cooking",
            "MODEL_NO": "WFE975H0HZ",
            "SERIAL": "000000000000",
            "DATA_MODEL_KEY": "DDM_COOKING_VESTA_V1",
        }
    )

    assert "SAIDVESTA1" in [oven.said for oven in http_manager.ovens]


async def test_message_callbacks_receive_whole_event_socket_messages(
    appliances_manager: AppliancesManager,
):
    http_manager = appliances_manager._http_appliances_manager
    oven = next(o for o in http_manager.ovens if o.said == "SAIDOVEN1")
    received: list[dict[str, Any]] = []

    def failing_callback(msg: dict[str, Any]) -> None:
        raise RuntimeError("boom")

    appliances_manager.register_message_callback(failing_callback)
    appliances_manager.register_message_callback(received.append)
    message = {
        "said": "SAIDOVEN1",
        "timestamp": 1,
        "attributeMap": {"Sys_AlertStatusNotification": 2},
        "processedValueMap": {
            "Sys_AlertStatusNotification": "PreheatComplete",
            "previousValueMap": {"Sys_AlertStatusNotification": "1"},
        },
    }
    http_manager._event_socket_callback(json.dumps(message))
    http_manager._event_socket_callback(
        json.dumps({"said": "UNKNOWN", "timestamp": 2, "attributeMap": {}})
    )

    # A failing callback neither stops the others nor the attribute update.
    assert received == [
        message,
        {"said": "UNKNOWN", "timestamp": 2, "attributeMap": {}},
    ]
    assert oven._get_attribute("Sys_AlertStatusNotification") == "2"

    appliances_manager.unregister_message_callback(received.append)
    http_manager._event_socket_callback(json.dumps(message))
    assert len(received) == 2
