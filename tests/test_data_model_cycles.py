import json
from typing import Any

import pytest
from aiointercept import aiointercept

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.capabilities import (
    Cycle,
    CycleParameter,
    parse_cycles,
    parse_microwave_capability_profile,
    parse_oven_capability_profile,
)
from whirlpool.httpapi.microwave import Microwave
from whirlpool.oven import Cavity

from . import DATA_DIR

MIDI_DATA_MODEL = "capability_DDM_COOKING_BI_MIDI_STEAM_TOURMALINE_V2.json"
OVEN_DATA_MODEL = "capability_DDM_COOKING_BIO_SELF_CLEAN_TOURMALINE_V1.json"


def _load(name: str) -> dict[str, Any]:
    with open(DATA_DIR / name) as f:
        return json.load(f)


def _by_name(cycles: tuple[Cycle, ...]) -> dict[str, Cycle]:
    return {cycle.name: cycle for cycle in cycles}


def test_microwave_cycles() -> None:
    cycles = _by_name(parse_microwave_capability_profile(_load(MIDI_DATA_MODEL)).cycles)

    microwave = cycles["modeEMEAMWOMicrowave"]
    assert microwave.key == "Mwo_ModeSetCookManual"
    assert microwave.category == ("eMEAManualFunctions",)
    # "Manual" is the enum name of raw value 1
    assert microwave.attributes == {"Mwo_ModeSetCook": "1"}
    assert microwave.parameters == {
        "Mwo_TimeSetCookTimeSet": CycleParameter(
            attribute="Mwo_TimeSetCookTimeSet",
            required=True,
            default="60",
            minimum=5,
            maximum=5400,
            step=1,
        ),
        "Mwo_CycleSetCookPowerWatts": CycleParameter(
            attribute="Mwo_CycleSetCookPowerWatts",
            required=True,
            default="1000",
            values=("90", "160", "350", "500", "650", "800", "1000"),
        ),
    }
    # The microwave refuses it until its door is opened and closed
    assert microwave.preconditions == {"Mwo_CycleStatusLimitedCycle": True}

    convect = cycles["modeEMEAMWOForcedAir"]
    temp = convect.parameters["Mwo_CycleSetTargetTemp"]
    # Tenths of a degree, in steps of 5 degrees
    assert (temp.minimum, temp.maximum, temp.step) == (300, 2250, 50)
    assert temp.temperature is True
    assert temp.required is True
    assert convect.parameters["Mwo_CycleSetPreheatOn"].values == ("0", "1")
    assert convect.parameters["Mwo_CycleSetPreheatOn"].default == "1"
    assert convect.parameters["Mwo_TimeSetDelayTime"].required is False
    assert convect.preconditions == {}

    grill = cycles["modeEMEAMWOGrill"]
    assert grill.attributes == {"Mwo_ModeSetBroilAndGrill": "1"}
    assert grill.fixed == {"Mwo_CycleSetBroilLevel": "5"}

    turbo_grill_mw = cycles["modeEMEAMWOTurboGrillMW"]
    assert turbo_grill_mw.attributes == {"Mwo_ModeSetBroilAndGrill": "6"}
    broil = turbo_grill_mw.parameters["Mwo_CycleSetBroilLevel"]
    assert broil.values == ("5",)
    assert broil.labels == {"5": "BroilLevelHigh"}

    bread_proof = cycles["modeEMEAMWOSPECIALFUNCTIONSRising"]
    assert bread_proof.category == (
        "eMEAManualFunctions",
        "modeCatEMEAMWOSPECIALFUNCTIONS",
    )
    assert bread_proof.attributes == {"Mwo_CycleSetBreadProof": "1"}
    # No temperature: the microwave picks it
    assert list(bread_proof.parameters) == ["Mwo_TimeSetCookTimeSet"]


def test_oven_cycles() -> None:
    profile = parse_oven_capability_profile(_load(OVEN_DATA_MODEL))
    assert list(profile.cycles) == [Cavity.Upper]
    cycles = _by_name(profile.cycles[Cavity.Upper])

    assert cycles["modeEMEABIOConventional"].attributes == {
        "OvenUpperCavity_CycleSetCommonMode": "2"
    }
    broil = cycles["modeEMEABIOGrill"].parameters["OvenUpperCavity_CycleSetBroilLevel"]
    assert broil.values == ("1", "3", "5")
    assert broil.default == "1"
    assert (
        "OvenUpperCavity_CycleSetTargetTemp"
        not in cycles["modeEMEABIOGrill"].parameters
    )

    biscuits = cycles["modeEMEABIOCook4Biscuits"]
    assert biscuits.category == ("eMEAManualFunctions", "modeCatEMEABIOCOOK4")
    assert biscuits.attributes == {"OvenUpperCavity_CycleSetMultiRackFood": "2"}
    temp = biscuits.parameters["OvenUpperCavity_CycleSetTargetTemp"]
    assert (temp.minimum, temp.maximum, temp.default) == (1300, 1500, "1350")

    frozen_pizza = cycles["modeEMEABIOFROZENBAKEPizzafrozen"]
    assert frozen_pizza.attributes == {"OvenUpperCavity_CycleSetFrozenBakeFood": "5"}
    cook_time = frozen_pizza.parameters["OvenUpperCavity_TimeSetCookTimeSet"]
    assert (cook_time.minimum, cook_time.maximum, cook_time.step) == (0, 43200, 60)

    # Assisted cycles take the food's quantity, sometimes as a choice
    pizza = cycles["foodEMEABIOPIZZAFOCACCIAPizzaThicksmart"]
    assert pizza.attributes == {"OvenUpperCavity_CulinaryCtrSetId": "468"}
    shape = pizza.parameters["OvenUpperCavity_CulinaryCtrSetQuantity"]
    assert shape.values == ("0", "10")
    assert shape.labels == {"0": "Round", "10": "Tray"}
    weight = cycles["foodEMEABIOBEEFRoastBeefsmart"].parameters[
        "OvenUpperCavity_CulinaryCtrSetQuantity"
    ]
    assert weight.display_unit == "grams"
    sausages = cycles["foodEMEABIOMEATDISHESSausagesWurstelsmart"].parameters[
        "OvenUpperCavity_CulinaryCtrSetQuantity"
    ]
    assert sausages.step == 2.5


def test_cycles_of_a_missing_cavity() -> None:
    assert parse_cycles(_load(OVEN_DATA_MODEL), "OvenLowerCavity") == ()
    profile = parse_oven_capability_profile(_load(OVEN_DATA_MODEL))
    assert Cavity.Lower not in profile.cycles


@pytest.mark.parametrize(
    "data_model",
    [
        {},
        {"personality": {"capability": [{"Capability": {"MwoCavity": None}}]}},
        {"personality": {"capability": [{"Capability": {"MwoCavity": {}}}]}},
        # A leaf without attributes, one setting two values, and bad specs
        {
            "personality": {
                "capability": [
                    {
                        "Capability": {
                            "MwoCavity": {
                                "SetCycle": {
                                    "A": {"Name": "a", "Attributes": {}},
                                    "B": {"Name": "b", "Attributes": {"X": [1, 2]}},
                                    "C": {"Name": "c", "Attributes": None},
                                }
                            }
                        }
                    }
                ]
            }
        },
    ],
)
def test_parse_microwave_profile_without_cycles(data_model: dict) -> None:
    assert parse_microwave_capability_profile(data_model).cycles == ()


def test_unknown_parameter_specs_are_left_out() -> None:
    data_model = {
        "personality": {
            "capability": [
                {
                    "Capability": {
                        "MwoCavity": {
                            "SetCycle": {
                                "K": {"Name": "k", "Attributes": {"Mwo_X": ["1"]}}
                            },
                            "CapabilityData": {
                                "K": {
                                    "Required": {
                                        "Mwo_A": {"Range": {"Min": "x", "Max": 1}},
                                        "Mwo_B": {"Something": []},
                                        "Mwo_C": None,
                                        "Mwo_D": {"List": [1, 2], "Default": 1},
                                    },
                                    "Precondition": {"Mwo_P": "yes"},
                                }
                            },
                        }
                    }
                }
            ]
        }
    }
    (cycle,) = parse_microwave_capability_profile(data_model).cycles
    assert list(cycle.parameters) == ["Mwo_D"]
    assert cycle.parameters["Mwo_D"].default == "1"
    assert cycle.preconditions == {}


async def test_microwave_gets_its_cycles(
    unconnected_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
) -> None:
    aiointercept_mock.post(
        backend_selector.device_data_model_url,
        payload={"SAIDMWO1": _load(MIDI_DATA_MODEL)},
    )
    assert await unconnected_manager.connect()
    mwo = next(m for m in unconnected_manager.microwaves if m.said == "SAIDMWO1")
    assert isinstance(mwo, Microwave)
    assert mwo.capability_profile is not None
    assert "modeEMEAMWOMicrowave" in _by_name(mwo.capability_profile.cycles)
