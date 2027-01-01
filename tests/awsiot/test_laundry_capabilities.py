"""Tests for laundry capability profiles."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from whirlpool.awsiot.capabilities import (
    CapabilityDownloadError,
    LaundryOption,
    has_dryer_cavity,
    has_microwave_cavity,
    has_washer_cavity,
    parse_laundry_capability_profile,
)
from whirlpool.awsiot.dryer import Dryer
from whirlpool.types import ApplianceInfo

_DATA_DIR = Path(__file__).parent.parent / "data" / "awsiot"

W11771387 = json.loads((_DATA_DIR / "capability_washer_W11771387.json").read_text())
W11812024 = json.loads((_DATA_DIR / "washer_capability.json").read_text())
W11804872 = json.loads((_DATA_DIR / "capability_dryer_W11804872.json").read_text())
DRYER_STATE = json.loads((_DATA_DIR / "dryer_state.json").read_text())


@pytest.mark.parametrize("raw", [W11771387, W11812024], ids=["W11771387", "W11812024"])
def test_washer_capability_declares_only_a_washer_cavity(raw: dict) -> None:
    assert has_washer_cavity(raw)
    assert not has_dryer_cavity(raw)
    assert not has_microwave_cavity(raw)


def test_dryer_capability_declares_only_a_dryer_cavity() -> None:
    assert has_dryer_cavity(W11804872)
    assert not has_washer_cavity(W11804872)
    assert not has_microwave_cavity(W11804872)


@pytest.mark.parametrize(
    "raw", [{"partNumber": "X"}, {"cavities": "not-a-dict"}, {"cavities": {}}]
)
def test_malformed_capability_declares_no_cavity(raw: dict) -> None:
    assert not has_dryer_cavity(raw)
    assert not has_washer_cavity(raw)


@pytest.mark.parametrize(
    ("raw", "part_number"),
    [(W11771387, "W11771387"), (W11812024, "W11812024")],
    ids=["W11771387", "W11812024"],
)
def test_profile_reads_part_number(raw: dict, part_number: str) -> None:
    profile = parse_laundry_capability_profile(raw, "washer")
    assert profile.part_number == part_number


def test_parsing_the_wrong_cavity_raises() -> None:
    with pytest.raises(CapabilityDownloadError):
        parse_laundry_capability_profile(W11771387, "dryer")


def test_profile_collects_cycles() -> None:
    profile = parse_laundry_capability_profile(W11812024, "washer")
    assert set(profile.cycles) == {"normal", "delicates"}


@pytest.mark.parametrize(
    ("bucket", "required"),
    [
        ("requiredOptions", True),
        ("optionalOptions", False),
        ("nonEditableOptions", False),
    ],
)
@pytest.mark.parametrize(
    ("raw_option", "default", "values", "changeable"),
    [
        pytest.param(
            {"default": "off", "enumeration": ["off", "on"], "changeable": ["sense"]},
            "off",
            ("off", "on"),
            ("sense",),
            id="complete",
        ),
        pytest.param({"changeable": ["sense"]}, None, (), ("sense",), id="no-default"),
        pytest.param({"default": 0}, None, (), (), id="non-string-default"),
    ],
)
def test_profile_parses_options(
    bucket: str,
    required: bool,
    raw_option: dict,
    default: str | None,
    values: tuple[str, ...],
    changeable: tuple[str, ...],
) -> None:
    raw = {
        "partNumber": "X",
        "cavities": {
            "washer": {
                "cycles": {"normal": {"whrOptions": {bucket: {"o": raw_option}}}}
            }
        },
    }
    profile = parse_laundry_capability_profile(raw, "washer")
    assert profile.cycles == {
        "normal": {
            "o": LaundryOption(
                default=default,
                values=values,
                changeable=changeable,
                required=required,
            )
        }
    }


@pytest.mark.parametrize(
    ("cycle", "option", "phases"),
    [
        pytest.param(
            "regularNormal",
            "soilLevel",
            ("sensing", "filling", "preWash"),
            id="declared",
        ),
        pytest.param("drainAndSpin", "spinSpeed", (), id="never-changeable"),
        pytest.param("drainAndSpin", "soilLevel", None, id="not-offered"),
    ],
)
def test_option_phases(cycle: str, option: str, phases: tuple[str, ...] | None) -> None:
    profile = parse_laundry_capability_profile(W11771387, "washer")
    assert profile.option_phases(cycle, option) == phases


@pytest.mark.parametrize(
    ("cycle", "option", "phase", "changeable"),
    [
        pytest.param("regularNormal", "soilLevel", "sensing", True, id="declared"),
        pytest.param("regularNormal", "soilLevel", "washing", False, id="other"),
        pytest.param("regularNormal", "soilLevel", None, False, id="no-phase"),
        pytest.param(None, "soilLevel", "sensing", False, id="no-cycle"),
        pytest.param("noSuchCycle", "soilLevel", "sensing", False, id="unknown-cycle"),
        pytest.param(
            "regularNormal", "noSuchOption", "sensing", False, id="unknown-option"
        ),
        pytest.param("drainAndSpin", "spinSpeed", "spin", False, id="never"),
    ],
)
def test_option_changeable(
    cycle: str | None, option: str, phase: str | None, changeable: bool
) -> None:
    profile = parse_laundry_capability_profile(W11771387, "washer")
    assert profile.option_changeable(cycle, option, phase) is changeable


def test_dryer_profile_reads_cycles_and_phases() -> None:
    profile = parse_laundry_capability_profile(W11804872, "dryer")
    assert profile.part_number == "W11804872"
    assert set(profile.cycles) == {
        "bedLinen",
        "bulky",
        "delicates",
        "ecoEnergy",
        "heavyLarge1",
        "myProgram",
        "normal",
        "quickDryCottons",
        "sanitize1",
        "steamRefresh",
        "timed40",
        "towels",
    }
    assert profile.option_phases("normal", "dryLevel") == ("sensing", "petsCare")
    assert profile.option_phases("timed40", "steam") == ()
    # A timed cycle declares no sensor dryness level.
    assert profile.option_phases("timed40", "dryLevel") is None


def _make_dryer() -> Dryer:
    mqtt = MagicMock()
    mqtt.client_id = "client"
    info = ApplianceInfo(
        said="WPR1D00000002",
        name="dryer",
        category="laundry",
        model_number="MGD7020RF0",
        serial_number="S",
    )
    dryer = Dryer(mqtt, info, parse_laundry_capability_profile(W11804872, "dryer"))
    dryer.update_state(DRYER_STATE)
    return dryer


def test_dryer_changeable_flags_are_false_in_standby() -> None:
    # dryer_state.json is in standby on "normal", with currentPhase "".
    dryer = _make_dryer()
    assert dryer.get_dryness_changeable() is False
    assert dryer.get_temperature_changeable() is False
    assert dryer.get_wrinkle_shield_changeable() is False


def test_dryer_changeable_flags_follow_the_phase() -> None:
    dryer = _make_dryer()
    dryer.update_state(
        {"dryer": {"applianceState": "running", "currentPhase": "sensing"}}
    )
    assert dryer.get_dryness_changeable() is True
    assert dryer.get_extra_power_changeable() is True
    dryer.update_state({"dryer": {"currentPhase": "coolDown"}})
    assert dryer.get_dryness_changeable() is False
    assert dryer.get_wrinkle_shield_changeable() is True


def test_dryer_changeable_flags_follow_the_cycle() -> None:
    dryer = _make_dryer()
    dryer.update_state(
        {
            "dryer": {
                "applianceState": "running",
                "currentPhase": "dry",
                "cycleName": "timed40",
            }
        }
    )
    assert dryer.get_dryness_changeable() is False
    assert dryer.get_steam_changeable() is False
    assert dryer.get_manual_dry_time_changeable() is True
