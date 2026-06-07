#!/usr/bin/env python3
"""
Catch the NEXT device that joins/interviews and bind it to a target group.
Use when you're resetting a dimmer but don't know its IEEE in advance.

    .venv/bin/python bind_next_join.py --to "Kitchen" --wait 250
"""
import argparse, json, sys, time, uuid
import paho.mqtt.client as mqtt
import z2mbind

ap = argparse.ArgumentParser()
ap.add_argument("--to", required=True)
ap.add_argument("--clusters", nargs="+", default=["genOnOff", "genLevelCtrl"])
ap.add_argument("--wait", type=int, default=250)
ap.add_argument("--host"); ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--user"); ap.add_argument("--password")
ap.add_argument("--base-topic", default="zigbee2mqtt2")
args = ap.parse_args()

cfg  = z2mbind.resolve_config(args)
base = cfg["base_topic"]
fired = [None]            # holds the ieee we bound
responses = {}
pending_txn = [None]

def fire(c, ieee, reason):
    if fired[0]:
        return
    fired[0] = ieee
    print(f"  ** {reason} for {ieee} — firing bind to '{args.to}'", flush=True)
    txn = uuid.uuid4().hex[:10]
    c.publish(f"{base}/bridge/request/device/bind", json.dumps({
        "from": ieee, "to": args.to, "clusters": args.clusters, "transaction": txn,
    }))
    pending_txn[0] = txn

def on_connect(c, u, f, rc, p=None):
    c.subscribe(f"{base}/bridge/event")
    c.subscribe(f"{base}/bridge/response/device/bind")
    print("Listening for the next device to join... reset/pair it now.", flush=True)

def on_message(c, u, msg):
    try: d = json.loads(msg.payload.decode())
    except: return
    t = msg.topic
    if t == f"{base}/bridge/event":
        etype = d.get("type", "")
        ieee  = (d.get("data") or {}).get("ieee_address", "")
        # only fire on a genuine join/interview (not bare announce from existing sleepy devices)
        if ieee and etype in ("device_joined", "device_interview"):
            print(f"  event: {etype}  ieee={ieee}", flush=True)
            fire(c, ieee, f"device {etype}")
    elif t == f"{base}/bridge/response/device/bind":
        txn = d.get("transaction")
        if txn: responses[txn] = d

if hasattr(mqtt, "CallbackAPIVersion"):
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="z2m-next-bind")
else:
    cl = mqtt.Client(client_id="z2m-next-bind")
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
    print("Timed out — no device joined.", flush=True)
    cl.loop_stop(); cl.disconnect(); sys.exit(1)

txn = pending_txn[0]
deadline = time.time() + 20
while txn and txn not in responses and time.time() < deadline:
    time.sleep(0.05)
cl.loop_stop(); cl.disconnect()

if txn and txn in responses:
    r = responses[txn]
    print(f"\nBound {fired[0]} -> {args.to}: {r.get('status','?')}  {r.get('error','')}", flush=True)
    sys.exit(0 if r.get("status") == "ok" else 1)
print(f"\nBound {fired[0]} -> {args.to}: no bridge response (may still be in flight)", flush=True)
sys.exit(1)
