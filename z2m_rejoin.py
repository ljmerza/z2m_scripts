#!/usr/bin/env python3
"""
z2m_rejoin — remove one or more devices, wait for each to re-join, rename it, then
optionally re-add it to its groups.

Devices are processed one at a time: each is removed, permit-join is opened, and the
script waits for that device to re-join (power-cycle it when prompted) before moving
on to the next. A device that fails or times out is logged and skipped; the run
continues with the remaining devices and prints a summary at the end.

Usage:
    .venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle" --rename "Kitchen Ceiling Middle" --groups "Kitchen"
    .venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle" --preset kitchen   # groups from preset
    .venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle"   # just remove + rejoin, no rename/groups
    .venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle" "Kitchen Ceiling Sink" --preset kitchen  # multiple
"""
import argparse, json, sys, time, uuid
from pathlib import Path

import paho.mqtt.client as mqtt
import z2mbind

try:
    import yaml
except ImportError:
    yaml = None

ap = argparse.ArgumentParser()
ap.add_argument("devices", nargs="+",
                help="friendly name(s) or IEEE of device(s) to remove and re-join")
ap.add_argument("--rename",  metavar="NAME",
                help="rename after rejoin (default: same name); single device only")
ap.add_argument("--groups",  nargs="+", metavar="GROUP",
                help="re-add to these groups after rejoin")
ap.add_argument("--preset",  metavar="PRESET",
                help="after rejoin, look up the device in this preset and re-add to its group")
ap.add_argument("--wait",    type=int, default=120, help="seconds to wait for rejoin")
ap.add_argument("--host"); ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--user"); ap.add_argument("--password")
ap.add_argument("--base-topic", default="zigbee2mqtt2")
args = ap.parse_args()

if args.rename and len(args.devices) > 1:
    ap.error("--rename can only be used with a single device "
             "(with multiple devices each keeps its original name)")

cfg  = z2mbind.resolve_config(args)
base = cfg["base_topic"]

responses    = {}
joined_ieee  = [None]
joined_name  = [None]

def on_connect(c, u, f, rc, p=None):
    c.subscribe(f"{base}/bridge/response/#")
    c.subscribe(f"{base}/bridge/event")

def on_message(c, u, msg):
    try: d = json.loads(msg.payload.decode())
    except: return
    txn = d.get("transaction")
    if txn: responses[txn] = d
    if msg.topic == f"{base}/bridge/event":
        etype  = d.get("type", "")
        data   = d.get("data") or {}
        ieee   = data.get("ieee_address", "")
        fn     = data.get("friendly_name", ieee)
        status = data.get("status", "")
        if ieee and etype == "device_joined":
            joined_ieee[0] = ieee
            joined_name[0] = fn
            print(f"  device joined: {fn} ({ieee})", flush=True)
        if etype == "device_interview" and status == "successful":
            print(f"  interview successful: {fn}", flush=True)

if hasattr(mqtt, "CallbackAPIVersion"):
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="z2m-rejoin")
else:
    cl = mqtt.Client(client_id="z2m-rejoin")
if cfg.get("user"):
    cl.username_pw_set(cfg["user"], cfg["password"])
cl.on_connect = on_connect
cl.on_message = on_message
cl.connect(cfg["host"], cfg["port"], 30)
cl.loop_start()
time.sleep(1)

def pub_wait(topic, payload, timeout=15):
    txn              = uuid.uuid4().hex[:8]
    payload["transaction"] = txn
    cl.publish(topic, json.dumps(payload))
    deadline = time.time() + timeout
    while txn not in responses and time.time() < deadline:
        time.sleep(0.05)
    return responses.get(txn, {"status": "timeout"})

# Load presets once (shared across all devices).
preset_data = None
if args.preset:
    presets_file = z2mbind.PRESETS_FILE
    if yaml is None:
        print("pyyaml not installed — skipping preset group lookup", flush=True)
    elif not presets_file.exists():
        print(f"presets file not found: {presets_file}", flush=True)
    else:
        presets     = yaml.safe_load(presets_file.read_text()) or {}
        preset_data = presets.get(args.preset)
        if preset_data is None:
            print(f"preset '{args.preset}' not found in presets.yaml", flush=True)


def reset_device(device):
    """Remove, rejoin, rename, and regroup one device. Returns (ok, detail)."""
    # 1. Remove device
    print(f"Removing '{device}'...", flush=True)
    r = pub_wait(f"{base}/bridge/request/device/remove",
                 {"id": device, "force": False})
    if r.get("status") == "error":
        print(f"  normal remove failed ({r.get('error','')}), trying force...", flush=True)
        r = pub_wait(f"{base}/bridge/request/device/remove",
                     {"id": device, "force": True})
    if r.get("status") not in ("ok",):
        print(f"  remove result: {r.get('status')} {r.get('error','')}", flush=True)
    else:
        print(f"  removed OK", flush=True)

    # 2. Enable permit join. Reset the join trackers so we capture *this* device's join.
    joined_ieee[0] = None
    joined_name[0] = None
    print("Enabling permit join (120s)...", flush=True)
    pub_wait(f"{base}/bridge/request/permit_join", {"value": True, "time": 120})

    # 3. Wait for device to rejoin
    print(f"Waiting up to {args.wait}s for device to re-join — power cycle it now...",
          flush=True)
    deadline = time.time() + args.wait
    while joined_ieee[0] is None and time.time() < deadline:
        time.sleep(0.2)

    if joined_ieee[0] is None:
        pub_wait(f"{base}/bridge/request/permit_join", {"value": False})
        return False, "timed out waiting for rejoin"

    ieee         = joined_ieee[0]
    current_name = joined_name[0]
    print(f"  joined as: {current_name} ({ieee})", flush=True)

    time.sleep(5)   # let interview finish

    # 4. Rename
    target_name = args.rename or device
    if current_name != target_name:
        print(f"Renaming '{current_name}' -> '{target_name}'...", flush=True)
        r = pub_wait(f"{base}/bridge/request/device/rename",
                     {"from": current_name, "to": target_name})
        if r.get("status") == "ok":
            print(f"  renamed OK", flush=True)
        else:
            r = pub_wait(f"{base}/bridge/request/device/rename",
                         {"from": ieee, "to": target_name})
            print(f"  rename by IEEE: {r.get('status')} {r.get('error','')}", flush=True)
    else:
        print(f"Name already '{target_name}', no rename needed.", flush=True)

    # 4b. Resolve preset group for this device
    groups = list(args.groups or [])
    if preset_data is not None:
        preset_group = preset_data.get("group")
        if preset_group is None:
            print(f"  preset '{args.preset}' has no 'group' field, skipping", flush=True)
        elif target_name not in preset_data.get("lights", []):
            print(f"  WARN: '{target_name}' not in preset '{args.preset}' lights; "
                  f"no group added", flush=True)
        elif preset_group not in groups:
            groups.append(preset_group)
            print(f"  preset '{args.preset}': will add to group '{preset_group}'",
                  flush=True)

    # 5. Re-add to groups
    if groups:
        time.sleep(2)
        for group in groups:
            print(f"Adding '{target_name}' to group '{group}'...", flush=True)
            r = pub_wait(f"{base}/bridge/request/group/members/add",
                         {"group": group, "device": target_name})
            print(f"  {r.get('status')} {r.get('error','')}", flush=True)

    # 6. Disable permit join
    pub_wait(f"{base}/bridge/request/permit_join", {"value": False})
    return True, f"rejoined as {ieee}, named '{target_name}'"


results = []
for i, device in enumerate(args.devices, 1):
    if len(args.devices) > 1:
        print(f"\n=== [{i}/{len(args.devices)}] {device} ===", flush=True)
    try:
        ok, detail = reset_device(device)
    except Exception as e:            # keep going with the rest of the batch
        ok, detail = False, f"error: {e}"
    results.append((device, ok, detail))

# Summary
print("\n=== Summary ===", flush=True)
for device, ok, detail in results:
    mark = "OK  " if ok else "FAIL"
    print(f"  [{mark}] {device} — {detail}", flush=True)

cl.loop_stop()
cl.disconnect()

if any(not ok for _, ok, _ in results):
    sys.exit(1)
