#!/usr/bin/env python3
"""
_watch.py — tail Zigbee2MQTT events in real time.

Shows device actions (dimmer presses/rotations), state changes, join/leave events,
and availability changes. Useful when pairing or debugging.

Usage:
    .venv/bin/python _watch.py                      # all events, run forever
    .venv/bin/python _watch.py --filter kitchen     # filter by device name
    .venv/bin/python _watch.py --actions            # only dimmer actions
    .venv/bin/python _watch.py --events             # only bridge events (join/leave/interview)
    .venv/bin/python _watch.py --state              # only state changes
    .venv/bin/python _watch.py --timeout 60         # stop after 60s
"""

import argparse
import json
import signal
import sys
import time

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("paho-mqtt not installed. Run ./setup.sh first.")

import z2mbind

ap = argparse.ArgumentParser(description="Watch Zigbee2MQTT events in real time")
ap.add_argument("--filter",  default="",
                help="only show messages from matching device names (case-insensitive)")
ap.add_argument("--actions", action="store_true", help="only show dimmer actions")
ap.add_argument("--events",  action="store_true",
                help="only show bridge events (join/leave/interview/announce)")
ap.add_argument("--state",   action="store_true", help="only show state changes")
ap.add_argument("--timeout", type=int, default=0,
                help="stop after N seconds (default: run forever, Ctrl-C to quit)")
ap.add_argument("--host"); ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--user"); ap.add_argument("--password")
ap.add_argument("--base-topic", default="zigbee2mqtt2")
args = ap.parse_args()

cfg  = z2mbind.resolve_config(args)
base = cfg["base_topic"]
filt = args.filter.lower()

STATE_KEYS = {"state", "brightness", "color_temp", "color", "power_on_behavior",
              "linkquality", "battery", "voltage"}


def ts():
    return time.strftime("%H:%M:%S")


def on_connect(c, u, f, rc, p=None):
    c.subscribe(f"{base}/#")


def on_message(c, u, msg):
    topic  = msg.topic
    suffix = topic[len(base) + 1:] if topic.startswith(base + "/") else topic

    try:
        d = json.loads(msg.payload.decode())
    except Exception:
        d = None

    # --- Bridge events ---
    if suffix == "bridge/event":
        if args.actions or args.state:
            return
        if not isinstance(d, dict):
            return
        etype = d.get("type", "")
        data  = d.get("data") or {}
        fn    = data.get("friendly_name", data.get("ieee_address", ""))
        if filt and filt not in fn.lower():
            return
        if etype == "device_joined":
            print(f"[{ts()}] JOIN      {fn}  ({data.get('ieee_address', '')})",
                  flush=True)
        elif etype == "device_leave":
            print(f"[{ts()}] LEAVE     {fn}  ({data.get('ieee_address', '')})",
                  flush=True)
        elif etype == "device_interview":
            print(f"[{ts()}] INTERVIEW {fn}  status={data.get('status', '')}",
                  flush=True)
        elif etype == "device_announce":
            print(f"[{ts()}] ANNOUNCE  {fn}", flush=True)
        else:
            print(f"[{ts()}] EVENT     {etype}  {fn}", flush=True)
        return

    # --- Skip other bridge internals ---
    if suffix.startswith("bridge/"):
        return

    # --- Availability ---
    if suffix.endswith("/availability"):
        if args.actions or args.state:
            return
        device_name = suffix[: suffix.rfind("/")]
        if filt and filt not in device_name.lower():
            return
        state = (d or {}).get("state", "?") if isinstance(d, dict) else "?"
        print(f"[{ts()}] AVAIL     {device_name!r}  {state}", flush=True)
        return

    # --- Device topic ---
    device_name = suffix
    if filt and filt not in device_name.lower():
        return
    if not isinstance(d, dict):
        return

    action = d.get("action")
    if action is not None:
        if args.events or args.state:
            return
        lq = d.get("linkquality", "")
        print(f"[{ts()}] ACTION    {device_name!r}  action={action!r}  lq={lq}",
              flush=True)
        return

    if not args.actions and not args.events:
        relevant = {k: v for k, v in d.items() if k in STATE_KEYS}
        if relevant:
            print(f"[{ts()}] STATE     {device_name!r}  {relevant}", flush=True)


if hasattr(mqtt, "CallbackAPIVersion"):
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="z2m-watch")
else:
    cl = mqtt.Client(client_id="z2m-watch")
if cfg.get("user"):
    cl.username_pw_set(cfg["user"], cfg.get("password"))
cl.on_connect = on_connect
cl.on_message = on_message
cl.connect(cfg["host"], cfg["port"], 30)

mode = ("dimmer actions" if args.actions
        else "bridge events" if args.events
        else "state changes" if args.state
        else "all events")
if filt:
    mode += f" (filter: {filt!r})"
duration = f"{args.timeout}s" if args.timeout else "forever (Ctrl-C to quit)"
print(f"Watching {base}/# for {mode} — {duration}", flush=True)

signal.signal(signal.SIGINT, lambda s, f: sys.exit(0))
cl.loop_start()

if args.timeout:
    time.sleep(args.timeout)
    cl.loop_stop()
    print("done.", flush=True)
else:
    try:
        while True:
            time.sleep(1)
    except SystemExit:
        cl.loop_stop()
        print("done.", flush=True)
