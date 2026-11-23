"""Tiny MQTT helpers. Run `python -m nutrimove.mq` to test your broker."""
import json
import threading

import paho.mqtt.client as mqtt

from .config import MQTT_HOST, MQTT_PORT, TOPIC_FOOD


def _new_client() -> mqtt.Client:
    return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)


class Publisher:
    """Keeps one connection open so replay scripts can publish many events."""

    def __init__(self, host: str = MQTT_HOST, port: int = MQTT_PORT):
        self.client = _new_client()
        self.client.connect(host, port)
        self.client.loop_start()

    def publish(self, topic: str, event: dict) -> None:
        self.client.publish(topic, json.dumps(event), qos=1).wait_for_publish()

    def close(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()


def subscribe(topics: list[str], handler, host: str = MQTT_HOST, port: int = MQTT_PORT) -> None:
    """Blocks forever. handler(topic: str, event: dict) is called for every message."""
    client = _new_client()

    def on_connect(c, userdata, flags, reason_code, properties):
        for t in topics:
            c.subscribe(t, qos=1)

    def on_message(c, userdata, msg):
        handler(msg.topic, json.loads(msg.payload))

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(host, port)
    client.loop_forever()


if __name__ == "__main__":
    # Smoke test: publish one event and check we receive it back from the broker.
    got = threading.Event()
    box = {}

    def on_connect(c, userdata, flags, reason_code, properties):
        c.subscribe(TOPIC_FOOD, qos=1)
        c.publish(TOPIC_FOOD, json.dumps({"hello": "nutrimove"}), qos=1)

    def on_message(c, userdata, msg):
        box["msg"] = json.loads(msg.payload)
        got.set()

    cl = _new_client()
    cl.on_connect, cl.on_message = on_connect, on_message
    cl.connect(MQTT_HOST, MQTT_PORT)
    cl.loop_start()
    ok = got.wait(5)
    cl.loop_stop()
    print("BROKER OK:" if ok else "NO MESSAGE RECEIVED - is the broker running?", box.get("msg", ""))
