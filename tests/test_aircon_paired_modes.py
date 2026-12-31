"""Turbo and Eco commands for HTTP air conditioners."""

import json
from typing import Any

import pytest
from aiointercept import aiointercept
from yarl import URL

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.capabilities import parse_aircon_capability_profile
from whirlpool.types import CommandStatus

from . import DATA_DIR

TURBO = "Cavity_OpSetTurboMode"
ECO = "Sys_OpSetEcoModeEnabled"


@pytest.fixture
def model() -> dict[str, Any]:
    with open(DATA_DIR / "capability_DDM_AIRCONDITIONER_AIRCONNECT_EMEA_V1.json") as f:
        return json.load(f)


@pytest.fixture
async def paired_manager(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    model: dict[str, Any],
) -> AppliancesManager:
    aiointercept_mock.post(
        backend_selector.device_data_model_url, payload={"SAIDAIRCON1": model}
    )
    assert await unconnected_manager.connect()
    return unconnected_manager


@pytest.mark.parametrize(
    ("index", "setter", "enabled", "expected"),
    [
        (0, "set_turbo_mode", True, {TURBO: "1", ECO: "0"}),
        (0, "set_eco_mode", True, {ECO: "1", TURBO: "0"}),
        (0, "set_turbo_mode", False, {TURBO: "0"}),
        (0, "set_eco_mode", False, {ECO: "0"}),
        # The second appliance has no data model.
        (1, "set_turbo_mode", True, {TURBO: "1"}),
        (1, "set_eco_mode", True, {ECO: "1"}),
    ],
)
async def test_mode_commands(
    paired_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    index: int,
    setter: str,
    enabled: bool,
    expected: dict[str, str],
) -> None:
    """Only enable commands on the profiled appliance clear the opposite mode."""
    ac = paired_manager.aircons[index]
    url = URL(backend_selector.appliance_command_url)
    aiointercept_mock.post(url, payload={"status": "00"})
    assert await getattr(ac, setter)(enabled)
    aiointercept_mock.assert_called_with(
        url,
        method="POST",
        json={
            "header": {"said": ac.said, "command": "setAttributes"},
            "body": expected,
        },
    )
    assert len(aiointercept_mock.requests[("POST", url)]) == 1


@pytest.mark.parametrize("mode", ["2", "4", "unknown", None])
async def test_blocked_eco_does_not_clear_turbo(
    paired_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    mode: str | None,
) -> None:
    """Avoid clearing Turbo in a disabled or unknown mode."""
    ac = paired_manager.aircons[0]
    attributes = {TURBO: {"value": "1"}}
    if mode is not None:
        attributes["Cavity_OpSetMode"] = {"value": mode}
    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(ac.said),
        payload={"attributes": attributes},
    )
    assert await ac.fetch_data()
    url = URL(backend_selector.appliance_command_url)
    aiointercept_mock.post(url, payload={"status": "00"})
    assert (await ac.set_eco_mode(True)).status is CommandStatus.FAILED
    assert ("POST", url) not in aiointercept_mock.requests
    assert await ac.set_eco_mode(False)


async def test_refused_pair_is_not_retried_separately(
    paired_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> None:
    ac = paired_manager.aircons[0]
    url = URL(backend_selector.appliance_command_url)
    aiointercept_mock.post(url, payload={"status": "02"})
    assert (await ac.set_turbo_mode(True)).status is CommandStatus.REFUSED
    assert len(aiointercept_mock.requests[("POST", url)]) == 1
    assert ac.get_turbo_mode() is False


@pytest.mark.parametrize(
    "enabled",
    [
        {TURBO: "1"},
        {TURBO: "1", ECO: "1"},
        {TURBO: "1", ECO: "0", "Sys_OpSetPowerOn": "1"},
        None,
    ],
)
def test_only_explicit_pairs(
    model: dict[str, Any], enabled: dict[str, str] | None
) -> None:
    """An unpaired or malformed command does not affect the opposite direction."""
    entry = model["personality"]["capability"][0]
    entry["Features"]["Common"]["TurboMode"]["Payload"]["Enabled"] = enabled
    del entry["ApplianceRulesets"]
    profile = parse_aircon_capability_profile(model)
    assert profile is not None
    assert not profile.turbo_disables_eco
    assert profile.eco_disables_turbo
    assert not profile.eco_disabled_modes


@pytest.mark.parametrize("change", [{"DeviceIO": "RO"}, {"DataType": "Integer"}])
def test_pair_requires_writable_booleans(
    model: dict[str, Any], change: dict[str, str]
) -> None:
    attributes = {a["M2MAttributeName"]: a for a in model["dataModel"]["attributes"]}
    attributes[ECO].update(change)
    profile = parse_aircon_capability_profile(model)
    assert profile is None or not (
        profile.turbo_disables_eco or profile.eco_disables_turbo
    )


def test_mismatched_mapping(model: dict[str, Any]) -> None:
    entry = model["personality"]["capability"][0]
    entry["AttributesMapping"]["AirConditionerCavity"]["EcoMode"] = "Other"
    profile = parse_aircon_capability_profile(model)
    assert profile is None or not (
        profile.turbo_disables_eco or profile.eco_disables_turbo
    )
