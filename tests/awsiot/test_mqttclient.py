"""MQTT submission results at the worker boundary."""

from unittest.mock import MagicMock

import paho.mqtt.client as mqtt
import pytest

from whirlpool.awsiot.mqttclient import MqttClient


async def test_publish_without_client() -> None:
    client = MqttClient(MagicMock())
    assert await client.publish("test", {}) is False


@pytest.mark.parametrize(
    ("rc", "accepted"),
    [
        (mqtt.MQTT_ERR_SUCCESS, True),
        (mqtt.MQTT_ERR_NO_CONN, False),
        (mqtt.MQTT_ERR_QUEUE_SIZE, False),
    ],
)
async def test_publish_reports_paho_result_once(rc: int, accepted: bool) -> None:
    client = MqttClient(MagicMock())
    paho = MagicMock(spec=mqtt.Client)
    paho.publish.return_value.rc = rc
    client._client = paho
    client._connected.set()
    assert await client.publish("test", {"id": 1}) is accepted
    paho.publish.assert_called_once_with("test", '{"id": 1}', qos=1)
