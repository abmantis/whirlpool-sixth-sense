"""Tests for laundry capability profiles."""

import json
from pathlib import Path

import pytest

from whirlpool.awsiot.capabilities import (
    CapabilityDownloadError,
    has_dryer_cavity,
    has_microwave_cavity,
    has_washer_cavity,
    parse_laundry_capability_profile,
)

_DATA_DIR = Path(__file__).parent.parent / "data" / "awsiot"

W11771387 = json.loads((_DATA_DIR / "capability_washer_W11771387.json").read_text())
W11812024 = json.loads((_DATA_DIR / "washer_capability.json").read_text())


@pytest.mark.parametrize("raw", [W11771387, W11812024], ids=["W11771387", "W11812024"])
def test_washer_capability_declares_only_a_washer_cavity(raw: dict) -> None:
    assert has_washer_cavity(raw)
    assert not has_dryer_cavity(raw)
    assert not has_microwave_cavity(raw)


def test_dryer_cavity_is_detected() -> None:
    raw = {"partNumber": "X", "cavities": {"dryer": {}}}
    assert has_dryer_cavity(raw)
    assert not has_washer_cavity(raw)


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
