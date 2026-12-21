import pytest
from aiointercept import aiointercept

from whirlpool.appliancesmanager import AppliancesManager
from whirlpool.backendselector import BackendSelector
from whirlpool.httpapi.microwave import Microwave
from whirlpool.types import CommandStatus


def _microwave(appliances_manager: AppliancesManager) -> Microwave:
    mwo = next(m for m in appliances_manager.microwaves if m.said == "SAIDMWO1")
    assert isinstance(mwo, Microwave)
    return mwo


@pytest.mark.parametrize(
    ["reply", "expected"],
    [
        ({"status": "00"}, CommandStatus.OK),
        ({"status": "02"}, CommandStatus.REFUSED),
        ({"status": "-1"}, CommandStatus.TIMEOUT),
        ({"status": "99"}, CommandStatus.UNKNOWN),
        ({}, CommandStatus.OK),
    ],
)
async def test_send_attributes_reports_command_status(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
    reply: dict,
    expected: CommandStatus,
):
    mwo = _microwave(appliances_manager)
    aiointercept_mock.post(backend_selector.appliance_command_url, payload=reply)

    result = await mwo.send_attributes({"Mwo_DisplaySetLightOn": "0"})

    assert result.status is expected
    assert bool(result) is (expected is CommandStatus.OK)
    assert result == (expected is CommandStatus.OK)


async def test_send_attributes_fails_on_http_error(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    mwo = _microwave(appliances_manager)
    aiointercept_mock.post(
        backend_selector.appliance_command_url, status=500, repeat=True
    )

    result = await mwo.send_attributes({"Mwo_DisplaySetLightOn": "0"})

    assert result.status is CommandStatus.FAILED
    assert not result


async def test_typed_setters_report_refusal(
    appliances_manager: AppliancesManager,
    backend_selector: BackendSelector,
    aiointercept_mock: aiointercept,
):
    mwo = _microwave(appliances_manager)
    aiointercept_mock.post(
        backend_selector.appliance_command_url, payload={"status": "02"}
    )

    assert (await mwo.set_cavity_light(False)).status is CommandStatus.REFUSED
