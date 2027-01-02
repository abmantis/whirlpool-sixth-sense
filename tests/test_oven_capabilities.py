import json

import aiohttp
import pytest
from aiointercept import aiointercept
from yarl import URL

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.auth import Auth
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.capabilities import (
    download_data_models,
    parse_oven_capability_profile,
)
from whirlpool.httpapi.oven import Oven
from whirlpool.oven import Cavity, CookMode, CookOperation

from . import DATA_DIR


async def test_supported_cook_modes(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    # The data model has no Air Fry, and lists Keep Warm under special functions.
    # Probe and assisted cycles, which set other attributes, are left out.
    for oven in appliances_manager.ovens:
        modes = oven.get_supported_cook_modes(Cavity.Upper)
        assert modes is not None
        assert {
            CookMode.Bake,
            CookMode.ConvectBake,
            CookMode.Broil,
            CookMode.ConvectBroil,
            CookMode.ConvectRoast,
            CookMode.KeepWarm,
        } <= modes
        assert CookMode.AirFry not in modes
        assert CookMode.Standby not in modes
        assert oven.get_supported_cook_modes(Cavity.Lower) is None

    # All ovens' data models come from a single request
    url = URL(backend_selector.device_data_model_url)
    assert len(aiointercept_mock.requests[("POST", url)]) == 1


async def test_supported_cook_modes_unknown_without_data_model(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> None:
    """An oven whose data model isn't returned keeps unknown capabilities."""
    with open(
        DATA_DIR / "capability_DDM_COOKING_BIO_STD_MEAT_PROBE_INDIGO_V2.json"
    ) as oven_cap_file:
        model = json.load(oven_cap_file)
    model["_id"] = None
    aiointercept_mock.post(
        backend_selector.device_data_model_url,
        payload={"SAIDOVEN1": model, "SAIDOVEN2": {"_id": None}},
    )
    assert await unconnected_manager.connect()
    ovens = {oven.said: oven for oven in unconnected_manager.ovens}
    assert ovens["SAIDOVEN1"].get_supported_cook_modes(Cavity.Upper)
    assert ovens["SAIDOVEN2"].get_supported_cook_modes(Cavity.Upper) is None
    assert ovens["SAIDOVEN3"].get_supported_cook_modes(Cavity.Upper) is None


async def test_supported_cook_modes_unknown_when_download_fails(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> None:
    """A failed data model download leaves every oven's capabilities unknown."""
    aiointercept_mock.post(
        backend_selector.device_data_model_url, status=503, repeat=True
    )
    assert await unconnected_manager.connect()
    assert unconnected_manager.ovens
    for oven in unconnected_manager.ovens:
        assert oven.get_supported_cook_modes(Cavity.Upper) is None


@pytest.mark.parametrize(
    "data_model",
    [
        {"dataModel": {"attributes": []}},
        {"dataModel": None},
        {"dataModel": {"attributes": None}},
        {"dataModel": {"attributes": [None]}},
        {"personality": None},
        {"personality": {"capability": None}},
        {"personality": {"capability": [None]}},
        {"personality": {"capability": [{"Capability": None}]}},
    ],
)
def test_parse_oven_capability_profile_unknown_data_model(data_model: dict) -> None:
    """A data model without a cycle tree leaves the supported modes unknown."""
    profile = parse_oven_capability_profile(data_model)
    assert profile.cook_modes == {}


def test_parse_oven_capability_profile_no_known_cook_mode():
    """Cycles that map to no known CookMode leave the supported modes unknown."""
    with open(
        DATA_DIR / "capability_DDM_COOKING_BIO_STD_MEAT_PROBE_INDIGO_V2.json"
    ) as f:
        data_model = json.load(f)
    set_cycle = data_model["personality"]["capability"][0]["Capability"][
        "OvenUpperCavity"
    ]["SetCycle"]
    set_cycle["eMEAManualFunctions"] = {
        "UnknownCycle": {
            "Name": "modeUnknown",
            "Attributes": {"OvenUpperCavity_CycleSetCommonMode": ["CommonModeUnknown"]},
        }
    }

    profile = parse_oven_capability_profile(data_model)
    assert profile.cook_modes == {}


@pytest.mark.parametrize(
    "response",
    [
        {"status": 500},
        {"body": "not json"},
        {"payload": {"OTHERSAID": {}}},
        {"exception": True},
    ],
)
async def test_download_data_model_failure(
    auth: Auth,
    backend_selector: BackendSelector,
    client_session_fixture: aiohttp.ClientSession,
    aiointercept_mock: aiointercept,
    response: dict,
):
    aiointercept_mock.post(
        backend_selector.device_data_model_url, repeat=True, **response
    )

    assert (
        await download_data_models(
            client_session_fixture, backend_selector, auth, ["SAIDOVEN1"]
        )
        == {}
    )


async def test_download_data_model_reauth(
    auth: Auth,
    backend_selector: BackendSelector,
    client_session_fixture: aiohttp.ClientSession,
    aiointercept_mock: aiointercept,
    mocker,
):
    do_auth = mocker.patch.object(auth, "do_auth", return_value=True)
    url = backend_selector.device_data_model_url
    aiointercept_mock.post(url, status=401)
    aiointercept_mock.post(url, payload={"SAIDOVEN1": {"ddm": {}}})

    assert await download_data_models(
        client_session_fixture, backend_selector, auth, ["SAIDOVEN1", "SAIDOVEN2"]
    ) == {"SAIDOVEN1": {"ddm": {}}}
    do_auth.assert_called_once()


def _data_model_with_cavities(*cavities: str) -> dict:
    """The real single-cavity oven data model, offering the given cavities."""
    with open(
        DATA_DIR / "capability_DDM_COOKING_BIO_STD_MEAT_PROBE_INDIGO_V2.json"
    ) as f:
        data_model = json.load(f)
    capability = data_model["personality"]["capability"][0]["Capability"]
    cavity_capability = capability.pop("OvenUpperCavity")
    capability.update({cavity: cavity_capability for cavity in cavities})
    return data_model


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["OvenUpperCavity"], {Cavity.Upper}),
        (["OvenLowerCavity"], {Cavity.Lower}),
        (["OvenUpperCavity", "OvenLowerCavity"], {Cavity.Upper, Cavity.Lower}),
        (["OvenUpperCavity", "HoodCavity"], {Cavity.Upper}),
        (["HoodCavity"], set()),
        ([], set()),
    ],
)
def test_parse_oven_capability_profile_cavities(
    names: list[str], expected: set[Cavity]
) -> None:
    profile = parse_oven_capability_profile(_data_model_with_cavities(*names))
    assert profile.cavities == expected


@pytest.mark.parametrize(
    ("names", "lower_state", "lower_exists"),
    [
        # Single-cavity ranges (e.g. WFE975H0HZ) report the lower cavity they
        # don't have as idle instead of "not present".
        (["OvenUpperCavity"], "0", False),
        (["OvenUpperCavity"], "4", False),
        # A double oven keeps its lower cavity whatever it is doing: on some
        # models state 4 means a delayed start, not a missing cavity.
        (["OvenUpperCavity", "OvenLowerCavity"], "0", True),
        (["OvenUpperCavity", "OvenLowerCavity"], "2", True),
        (["OvenUpperCavity", "OvenLowerCavity"], "4", True),
        # Without a usable data model, the reported state is all there is.
        ([], "0", True),
        ([], "4", False),
        (None, "0", True),
        (None, "4", False),
    ],
)
async def test_lower_cavity_exists_only_when_in_data_model(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    names: list[str] | None,
    lower_state: str,
    lower_exists: bool,
) -> None:
    models = {} if names is None else {"SAIDOVEN1": _data_model_with_cavities(*names)}
    aiointercept_mock.post(
        backend_selector.device_data_model_url, payload=models, repeat=True
    )
    assert await unconnected_manager.connect()
    oven = next(o for o in unconnected_manager.ovens if o.said == "SAIDOVEN1")

    with open(DATA_DIR / "mock_data.json") as f:
        payload = json.load(f)[oven.said]
    payload["attributes"]["OvenLowerCavity_OpStatusState"]["value"] = lower_state
    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(oven.said), payload=payload
    )
    assert await oven.fetch_data()

    assert oven.get_oven_cavity_exists(Cavity.Upper) is True
    assert oven.get_oven_cavity_exists(Cavity.Lower) is lower_exists


@pytest.mark.parametrize("upper_state", ["0", "2", "4"])
async def test_single_cavity_range(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    upper_state: str,
) -> None:
    """A WFE975H0HZ range, which reports an idle lower cavity it doesn't have."""
    with open(DATA_DIR / "capability_DDM_COOKING_VESTA_V1.json") as f:
        data_model = json.load(f)
    aiointercept_mock.post(
        backend_selector.device_data_model_url,
        payload={"SAIDOVEN1": data_model},
        repeat=True,
    )
    assert await unconnected_manager.connect()
    oven = next(o for o in unconnected_manager.ovens if o.said == "SAIDOVEN1")

    with open(DATA_DIR / "data_oven_WFE975H0HZ-dc5f5d5e.json") as f:
        payload = json.load(f)
    assert payload["attributes"]["OvenLowerCavity_OpStatusState"]["value"] == "0"
    # State 4 is a delayed start on this model
    payload["attributes"]["OvenUpperCavity_OpStatusState"]["value"] = upper_state
    aiointercept_mock.get(
        backend_selector.get_appliance_data_url(oven.said), payload=payload
    )
    assert await oven.fetch_data()

    assert oven.get_oven_cavity_exists(Cavity.Upper) is True
    assert oven.get_oven_cavity_exists(Cavity.Lower) is False


async def _oven_with_cycles(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    data_model: str = "DDM_COOKING_BIO_SELF_CLEAN_TOURMALINE_V1",
):
    with open(DATA_DIR / f"capability_{data_model}.json") as f:
        payload = {"SAIDOVEN1": json.load(f)}
    aiointercept_mock.post(backend_selector.device_data_model_url, payload=payload)
    assert await unconnected_manager.connect()
    return next(o for o in unconnected_manager.ovens if o.said == "SAIDOVEN1")


@pytest.mark.parametrize(
    ["cycle", "arguments", "expected_body"],
    [
        (
            "modeEMEABIOCook4Biscuits",
            {"target_temp": 140, "preheat": True, "duration_seconds": 1800},
            {
                "OvenUpperCavity_CycleSetMultiRackFood": "2",
                "OvenUpperCavity_CycleSetTargetTemp": "1400",
                "OvenUpperCavity_TimeSetCookTimeSet": "1800",
                "OvenUpperCavity_CycleSetPreheatOn": "1",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            # no temperature: the oven picks it
            "modeEMEABIOFROZENBAKEPizzafrozen",
            {},
            {
                "OvenUpperCavity_CycleSetFrozenBakeFood": "5",
                "OvenUpperCavity_OpSetOperations": "2",
            },
        ),
        (
            # by key, the grill level by name, modifying a running cycle
            "OvenUpperCavity_CycleSetCommonModeCommonModeBroil",
            {"broil_level": "BroilLevelHigh", "operation_type": CookOperation.Modify},
            {
                "OvenUpperCavity_CycleSetCommonMode": "8",
                "OvenUpperCavity_CycleSetBroilLevel": "5",
                "OvenUpperCavity_OpSetOperations": "4",
            },
        ),
    ],
)
async def test_start_cycle(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    cycle: str,
    arguments: dict,
    expected_body: dict,
) -> None:
    oven = await _oven_with_cycles(
        unconnected_manager, backend_selector, aiointercept_mock
    )
    url = backend_selector.appliance_command_url
    aiointercept_mock.post(url, payload={"status": "00"})

    result = await oven.start_cycle(cycle, **arguments)

    assert result
    request = aiointercept_mock.requests[("POST", URL(url))][0]
    assert request.kwargs is not None
    sent = request.kwargs.get("json")
    assert isinstance(sent, dict)
    assert sent["body"] == expected_body
    assert list(sent["body"])[-1] == "OvenUpperCavity_OpSetOperations"


@pytest.mark.parametrize(
    ["data_model", "reported", "cycle", "arguments", "expected_body"],
    [
        pytest.param(
            "DDM_COOKING_BIO_SELF_CLEAN_TOURMALINE_V1",
            {
                "OpStatusState": "2",
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1600",
                "TimeSetCookTimeSet": "1800",
                "TimeStatusCookTimeRemaining": "1753",
            },
            "modeEMEABIOConventional",
            {"target_temp": 170},
            {
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1700",
                "TimeSetCookTimeSet": "1753",
            },
            id="temperature while cooking",
        ),
        pytest.param(
            "DDM_COOKING_BIO_SELF_CLEAN_TOURMALINE_V1",
            {
                "OpStatusState": "1",
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1600",
                "CycleSetPreheatOn": "1",
                "TimeSetCookTimeSet": "1800",
                "TimeStatusCookTimeRemaining": "1800",
            },
            "modeEMEABIOConventional",
            {"target_temp": 170},
            {
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1700",
                "CycleSetPreheatOn": "1",
                "TimeSetCookTimeSet": "1800",
            },
            id="temperature while preheating",
        ),
        pytest.param(
            "DDM_COOKING_BIO_STD_MEAT_PROBE_INDIGO_V2",
            {
                "OpStatusState": "4",
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1600",
                "TimeSetCookTimeSet": "1800",
                "TimeStatusCookTimeRemaining": "0",
                "TimeSetDelayTime": "3600",
                "TimeStatusDelayTimeRemaining": "2345",
            },
            "modeEMEABIOConventional",
            {"target_temp": 170},
            {
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1700",
                "TimeSetCookTimeSet": "1800",
                "TimeSetDelayTime": "2345",
            },
            id="temperature while waiting for a delayed start",
        ),
        pytest.param(
            "DDM_COOKING_BIO_SELF_CLEAN_TOURMALINE_V1",
            {
                "OpStatusState": "2",
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1600",
                "CycleSetPreheatOn": "1",
                "TimeStatusCookTimeRemaining": "0",
            },
            "modeEMEABIOConventional",
            {"preheat": False},
            {
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1600",
                "CycleSetPreheatOn": "0",
            },
            id="preheat",
        ),
        pytest.param(
            "DDM_COOKING_BIO_SELF_CLEAN_TOURMALINE_V1",
            {
                "OpStatusState": "2",
                "CycleSetCommonMode": "8",
                "CycleSetBroilLevel": "5",
                "TimeSetCookTimeSet": "1800",
                "TimeStatusCookTimeRemaining": "1753",
            },
            "modeEMEABIOGrill",
            {"duration_seconds": 600},
            {
                "CycleSetCommonMode": "8",
                "CycleSetBroilLevel": "5",
                "TimeSetCookTimeSet": "600",
            },
            id="cook time",
        ),
        pytest.param(
            "DDM_COOKING_BIO_SELF_CLEAN_TOURMALINE_V1",
            {
                "OpStatusState": "2",
                "CycleSetCommonMode": "2",
                "CycleSetTargetTemp": "1600",
                "TimeSetCookTimeSet": "1800",
                "TimeStatusCookTimeRemaining": "1753",
            },
            "modeEMEABIOGrill",
            {},
            {"CycleSetCommonMode": "8", "CycleSetBroilLevel": "1"},
            id="another cycle takes its own defaults",
        ),
    ],
)
async def test_modify_cycle_keeps_current_values(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    data_model: str,
    reported: dict[str, str],
    cycle: str,
    arguments: dict,
    expected_body: dict[str, str],
) -> None:
    oven = await _oven_with_cycles(
        unconnected_manager, backend_selector, aiointercept_mock, data_model
    )
    assert isinstance(oven, Oven)
    oven.update_attributes({f"OvenUpperCavity_{k}": v for k, v in reported.items()}, 0)
    url = backend_selector.appliance_command_url
    aiointercept_mock.post(url, payload={"status": "00"})

    assert await oven.start_cycle(
        cycle, operation_type=CookOperation.Modify, **arguments
    )

    request = aiointercept_mock.requests[("POST", URL(url))][0]
    assert request.kwargs is not None
    sent = request.kwargs.get("json")
    assert isinstance(sent, dict)
    assert sent["body"] == {
        f"OvenUpperCavity_{k}": v for k, v in expected_body.items()
    } | {"OvenUpperCavity_OpSetOperations": "4"}
    assert list(sent["body"])[-1] == "OvenUpperCavity_OpSetOperations"


async def test_start_cycle_rejects_unknown_cycles_and_values(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> None:
    oven = await _oven_with_cycles(
        unconnected_manager, backend_selector, aiointercept_mock
    )
    assert oven.get_cycles(Cavity.Lower) is None
    with pytest.raises(ValueError, match="Unknown cycle"):
        await oven.start_cycle("nope")
    with pytest.raises(ValueError, match="Unknown cycle"):
        await oven.start_cycle("modeEMEABIOConventional", Cavity.Lower)
    with pytest.raises(ValueError, match="at most"):
        await oven.start_cycle("modeEMEABIOSPECIALFUNCTIONSRising", target_temp=50)
    url = backend_selector.appliance_command_url
    assert ("POST", URL(url)) not in aiointercept_mock.requests


@pytest.mark.parametrize(
    ["reported", "expected"],
    [
        ({"CycleSetCommonMode": "0"}, None),
        ({"CycleSetCommonMode": "2"}, "modeEMEABIOConventional"),
        ({"CycleSetMultiRackFood": "2"}, "modeEMEABIOCook4Biscuits"),
        ({"CycleSetFrozenBakeFood": "5"}, "modeEMEABIOFROZENBAKEPizzafrozen"),
    ],
)
async def test_get_cycle(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    reported: dict[str, str],
    expected: str | None,
) -> None:
    oven = await _oven_with_cycles(
        unconnected_manager, backend_selector, aiointercept_mock
    )
    assert isinstance(oven, Oven)
    oven.update_attributes({f"OvenUpperCavity_{k}": v for k, v in reported.items()}, 0)

    cycle = oven.get_cycle()

    assert (cycle.name if cycle else None) == expected
    assert oven.get_cycle(Cavity.Lower) is None


async def test_cycles_unknown_without_data_model(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> None:
    aiointercept_mock.post(
        backend_selector.device_data_model_url, status=503, repeat=True
    )
    assert await unconnected_manager.connect()
    for oven in unconnected_manager.ovens:
        assert oven.get_cycles() is None
        assert oven.get_cycle() is None
