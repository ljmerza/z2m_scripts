#!/usr/bin/env python3
"""
Fire a bind the instant a device joins/announces — catches the brief awake window
right after pairing before a sleepy device goes back to sleep.

Usage:
    .venv/bin/python z2m_bind_on_join.py \
        --ieee 0xffff000fe7fc9e05 \
        --from "Kitchen Pantry Dimmer" \
        --to "Kitchen" --group

    Then immediately pair/re-pair the device in z2m.
"""
import argparse, json, sys, time, uuid
import paho.mqtt.client as mqtt
import z2mbind

ap = argparse.ArgumentParser()
ap.add_argument("--ieee", required=True, help="IEEE address of the dimmer to watch for")
ap.add_argument("--from", dest="from_", required=True)
ap.add_argument("--to", required=True)
ap.add_argument("--group", action="store_true")
ap.add_argument("--clusters", nargs="+", default=["genOnOff","genLevelCtrl"])
ap.add_argument("--wait", type=int, default=300, help="seconds to wait for device to join")
ap.add_argument("--host"); ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--user"); ap.add_argument("--password")
ap.add_argument("--base-topic", default="zigbee2mqtt2")
args = ap.parse_args()

cfg   = z2mbind.resolve_config(args)
base  = cfg["base_topic"]
ieee  = args.ieee.lower()
fired = [False]
responses = {}

def try_bind(cl, reason):
    if fired[0]:
        return
    fired[0] = True
    print(f"  ** {reason} — firing bind immediately", flush=True)
    txn = uuid.uuid4().hex[:10]
    payload = {
        "from": args.from_,
        "to":   args.to,
        "clusters": args.clusters,
        "transaction": txn,
    }
    cl.publish(f"{base}/bridge/request/device/bind", json.dumps(payload))
    return txn

pending_txn = [None]

def on_connect(c, u, f, rc, p=None):
    c.subscribe(f"{base}/bridge/event")
    c.subscribe(f"{base}/bridge/response/device/bind")
    # also subscribe to both possible topic names (ieee and friendly name)
    c.subscribe(f"{base}/{args.from_}")
    c.subscribe(f"{base}/{ieee}")
    print(f"Listening — pair '{args.from_}' ({ieee}) in z2m now...", flush=True)

def on_message(c, u, msg):
    try: d = json.loads(msg.payload.decode())
    except: return
    t = msg.topic

    if t == f"{base}/bridge/event":
        ev_ieee = (d.get("data") or {}).get("ieee_address","").lower()
        etype   = d.get("type","")
        if ev_ieee == ieee and etype in ("device_announce","device_joined","device_interview"):
            print(f"  event: {etype}", flush=True)
            txn = try_bind(c, f"device {etype}")
            if txn: pending_txn[0] = txn
    elif t in (f"{base}/{args.from_}", f"{base}/{ieee}"):
        # any state publish means device is awake
        txn = try_bind(c, "device state publish")
        if txn: pending_txn[0] = txn
    elif t == f"{base}/bridge/response/device/bind":
        txn = d.get("transaction")
        if txn: responses[txn] = d

if hasattr(mqtt, "CallbackAPIVersion"):
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="z2m-join-bind")
else:
    cl = mqtt.Client(client_id="z2m-join-bind")
if cfg.get("user"):
    cl.username_pw_set(cfg["user"], cfg["password"])
cl.on_connect = on_connect
cl.on_message = on_message
cl.connect(cfg["host"], cfg["port"], 30)
cl.loop_start()

deadline = time.time() + args.wait
while not fired[0] and time.time() < deadline:
    time.sleep(0.1)

if not fired[0]:
    print("Timed out — device never joined.", flush=True)
    cl.loop_stop(); cl.disconnect(); sys.exit(1)

# wait for response
txn = pending_txn[0]
deadline = time.time() + 20
while txn and txn not in responses and time.time() < deadline:
    time.sleep(0.05)

cl.loop_stop(); cl.disconnect()

if txn and txn in responses:
    r = responses[txn]
    status = r.get("status","?")
    print(f"\nResult: {status}  {r.get('error','')}", flush=True)
    sys.exit(0 if status == "ok" else 1)
else:
    print("\nResult: no response from bridge (bind may still be in flight)", flush=True)
    sys.exit(1)
