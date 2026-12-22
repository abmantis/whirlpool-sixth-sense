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
from whirlpool.oven import Cavity, CookMode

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
    appliances_manager: AppliancesManager,
):
    """An oven whose data model isn't returned keeps unknown capabilities."""
    http_manager = appliances_manager._http_appliances_manager
    http_manager._add_appliance(
        {
            "SAID": "SAIDOVENNOCAP",
            "APPLIANCE_NAME": "Oven",
            "CATEGORY_NAME": "Cooking",
            "DATA_MODEL_KEY": "DDM_COOKING_BIO_STD_MEAT_PROBE_INDIGO_V2",
        }
    )

    oven = next(o for o in http_manager.ovens if o.said == "SAIDOVENNOCAP")
    assert oven.capability_profile is None
    assert oven.get_supported_cook_modes(Cavity.Upper) is None
    # The other ovens still got theirs
    assert http_manager.ovens[0].get_supported_cook_modes(Cavity.Upper)


async def test_supported_cook_modes_unknown_when_download_fails(
    appliances_manager: AppliancesManager, mocker
):
    """A failed data model download leaves every oven's capabilities unknown."""
    http_manager = appliances_manager._http_appliances_manager
    oven_saids = {oven.said for oven in http_manager.ovens}
    assert oven_saids
    mocker.patch(
        "whirlpool.httpapi.appliancesmanager.download_data_models", return_value={}
    )

    assert await http_manager._fetch_appliances()

    assert {oven.said for oven in http_manager.ovens} == oven_saids
    for oven in http_manager.ovens:
        assert oven.get_supported_cook_modes(Cavity.Upper) is None


async def test_null_model_ids_keep_oven_profiles_separate(
    appliances_manager: AppliancesManager, mocker
) -> None:
    http_manager = appliances_manager._http_appliances_manager
    first, second = http_manager.ovens[:2]
    with open(
        DATA_DIR / "capability_DDM_COOKING_BIO_STD_MEAT_PROBE_INDIGO_V2.json"
    ) as f:
        model = json.load(f)
    model["_id"] = None
    mocker.patch(
        "whirlpool.httpapi.appliancesmanager.download_data_models",
        return_value={first.said: model, second.said: {"_id": None}},
    )

    assert await http_manager._fetch_appliances()

    ovens = {oven.said: oven for oven in http_manager.ovens}
    assert ovens[first.said].get_supported_cook_modes(Cavity.Upper)
    assert ovens[second.said].get_supported_cook_modes(Cavity.Upper) is None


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
