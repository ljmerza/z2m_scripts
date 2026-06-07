#!/usr/bin/env python3
"""Trigger a Zigbee2MQTT OTA firmware-update check for one or more devices.

Publishes to <base>/bridge/request/device/ota_update/check and reports whether
an update is available. Reuses z2mbind config/credentials handling.

    .venv/bin/python z2m_ota_check.py "Kitchen Ceiling Sink" "Kitchen Ceiling Fridge"
"""

import argparse
import json
import sys
import time

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("paho-mqtt not installed. Run ./setup.sh first.")

import z2mbind


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("devices", nargs="+", help="friendly names to check")
    ap.add_argument("--timeout", type=float, default=120.0,
                    help="seconds to wait for all responses (default 120)")
    ap.add_argument("--host"); ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--user"); ap.add_argument("--password")
    ap.add_argument("--base-topic", default="zigbee2mqtt2")
    args = ap.parse_args()

    cfg = z2mbind.resolve_config(args)
    bt = cfg["base_topic"]
    resp_topic = f"{bt}/bridge/response/device/ota_update/check"
    req_topic = f"{bt}/bridge/request/device/ota_update/check"

    results = {}

    def on_connect(c, u, f, rc, p=None):
        c.subscribe(resp_topic)

    def on_message(c, u, msg):
        try:
            payload = json.loads(msg.payload.decode())
        except (ValueError, UnicodeDecodeError):
            return
        data = payload.get("data") or {}
        dev = data.get("id")
        if dev in args.devices:
            results[dev] = payload

    if hasattr(mqtt, "CallbackAPIVersion"):
        cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="z2m-ota")
    else:
        cl = mqtt.Client(client_id="z2m-ota")
    if cfg.get("user"):
        cl.username_pw_set(cfg["user"], cfg.get("password"))
    cl.on_connect = on_connect
    cl.on_message = on_message
    cl.connect(cfg["host"], cfg["port"], 30)
    cl.loop_start()
    time.sleep(1.0)  # let subscription settle

    for dev in args.devices:
        print(f"-> requesting OTA check: {dev}", flush=True)
        cl.publish(req_topic, json.dumps({"id": dev}))

    deadline = time.time() + args.timeout
    while len(results) < len(args.devices) and time.time() < deadline:
        time.sleep(0.2)

    cl.loop_stop(); cl.disconnect()

    print()
    for dev in args.devices:
        r = results.get(dev)
        if r is None:
            print(f"  {dev}: no response (timed out)")
            continue
        if r.get("status") == "error":
            print(f"  {dev}: ERROR — {r.get('error')}")
            continue
        avail = (r.get("data") or {}).get("update_available")
        print(f"  {dev}: update available = {avail}")

    if len(results) < len(args.devices):
        sys.exit(1)


if __name__ == "__main__":
    main()
