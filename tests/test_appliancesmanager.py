import asyncio
import json
from collections.abc import Sequence
from contextlib import suppress
from typing import Any
from unittest.mock import AsyncMock

import pytest
from aiointercept import aiointercept
from yarl import URL

from tests import ACCOUNT_ID, DATA_DIR
from tests.awsiot.mocks import MWO_SAID
from whirlpool.appliance import Appliance
from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.auth import Auth
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi import appliancesmanager as http_appliancesmanager
from whirlpool.types import ApplianceAlert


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


async def test_capabilities_override_model_names(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> None:
    with open(
        DATA_DIR / "capability_DDM_AIRCONDITIONER_AIRCONNECT_EMEA_V1.json"
    ) as aircon_cap_file:
        aircon = json.load(aircon_cap_file)
    with open(
        DATA_DIR / "capability_DDM_COOKING_BIO_STD_MEAT_PROBE_INDIGO_V2.json"
    ) as oven_cap_file:
        oven = json.load(oven_cap_file)
    with open(DATA_DIR / "mock_data.json") as data_file:
        saids = set(json.load(data_file))
    manager = unconnected_manager
    url = URL(backend_selector.device_data_model_url)
    aiointercept_mock.post(
        url,
        payload={
            "SAIDUNSUPPORTED1": aircon,
            "SAIDFRIDGE2": oven,
            # Attributes alone must not override the model name.
            "SAIDFRIDGE1": {"dataModel": aircon["dataModel"]},
        },
    )
    assert await manager.connect()

    requests = aiointercept_mock.requests[("POST", url)]
    assert len(requests) == 1
    assert set((await requests[0].json())["saIdList"]) == saids
    assert not manager.unsupported_appliances
    assert {a.said for a in manager.aircons} == {
        "SAIDAIRCON1",
        "SAIDAIRCON2",
        "SAIDUNSUPPORTED1",
    }
    assert [a.said for a in manager.refrigerators] == ["SAIDFRIDGE1"]
    assert next(
        a for a in manager.ovens if a.said == "SAIDFRIDGE2"
    ).get_supported_cook_modes()


@pytest.mark.parametrize(
    ("said", "cavities", "group"),
    [
        ("SAIDUNSUPPORTED1", ("DryCavity",), "dryers"),
        ("SAIDUNSUPPORTED1", ("WashCavity",), "washers"),
        ("SAIDUNSUPPORTED1", ("MwoCavity",), "microwaves"),
        # Only the fridge model known to fit the Refrigerator class is supported
        ("SAIDFRIDGE1", ("RefrigeratorCavity",), "refrigerators"),
        ("SAIDUNSUPPORTED1", ("RefrigeratorCavity",), "unsupported_appliances"),
        ("SAIDUNSUPPORTED1", ("OvenLowerCavity",), "ovens"),
        ("SAIDUNSUPPORTED1", ("OvenUpperCavity", "OvenLowerCavity"), "ovens"),
    ],
)
async def test_appliance_type_from_capability_keys(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    said: str,
    cavities: tuple[str, ...],
    group: str,
) -> None:
    capability = {name: {} for name in cavities}
    aiointercept_mock.post(
        backend_selector.device_data_model_url,
        payload={said: {"personality": {"capability": [{"Capability": capability}]}}},
    )
    assert await unconnected_manager.connect()
    assert any(a.said == said for a in getattr(unconnected_manager, group))


async def wait_all_fetched_again(
    mocks: dict[str, Any], counts_before: dict[str, int]
) -> None:
    """Wait until the keepalive has fetched every mocked appliance again."""

    def not_fetched() -> list[str]:
        return [
            said
            for said, mock in mocks.items()
            if mock.call_count <= counts_before[said]
        ]

    with suppress(TimeoutError):
        async with asyncio.timeout(2):
            while not_fetched():
                await asyncio.sleep(0.01)
    assert not not_fetched()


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


async def test_alert_callbacks_receive_changed_alerts(
    appliances_manager: AppliancesManager,
):
    http_manager = appliances_manager._http_appliances_manager
    oven = next(o for o in http_manager.ovens if o.said == "SAIDOVEN1")
    received: list[list[ApplianceAlert]] = []

    def failing_callback(alerts: list[ApplianceAlert]) -> None:
        raise RuntimeError("boom")

    oven.register_alert_callback(failing_callback)
    oven.register_alert_callback(received.append)

    def send(attributes: dict[str, Any], processed: dict[str, Any]) -> None:
        http_manager._event_socket_callback(
            json.dumps(
                {
                    "said": "SAIDOVEN1",
                    "timestamp": 1,
                    "attributeMap": attributes,
                    "processedValueMap": processed,
                }
            )
        )

    send(
        {
            "Sys_AlertStatusNotification": 2,
            "Sys_AlertStatusFaultCode": 0,
            "Cavity_OpStatusDoorOpen": 1,
        },
        {
            "Sys_AlertStatusNotification": "PreheatComplete",
            "previousValueMap": {
                "Sys_AlertStatusNotification": "1",
                "Sys_AlertStatusFaultCode": "0",
            },
        },
    )

    # Only alerts that changed are passed on, and a failing callback stops
    # neither the others nor the attribute update.
    assert received == [
        [
            ApplianceAlert(
                attribute="Sys_AlertStatusNotification",
                value="2",
                decoded="PreheatComplete",
                previous="1",
            )
        ]
    ]
    assert oven._get_attribute("Sys_AlertStatusNotification") == "2"

    # Without previous values every alert counts; no alert, no call.
    send({"Mwo_DisplaySetZonedMessage": 7}, {})
    send({"Cavity_OpStatusDoorOpen": 0}, {})
    assert received[1:] == [
        [ApplianceAlert(attribute="Mwo_DisplaySetZonedMessage", value="7")]
    ]

    oven.unregister_alert_callback(received.append)
    send({"Sys_AlertStatusNotification": 3}, {})
    assert len(received) == 2
