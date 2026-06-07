#!/usr/bin/env python3
"""
z2m_devices — list all Zigbee2MQTT devices with the info needed for z2mbind.py.

Usage:
    .venv/bin/python z2m_devices.py               # all devices
    .venv/bin/python z2m_devices.py kitchen        # filter by name (case-insensitive)
    .venv/bin/python z2m_devices.py --dimmers      # only devices with genOnOff/genLevelCtrl outputs
    .venv/bin/python z2m_devices.py --lights       # only devices with genOnOff/genLevelCtrl inputs
    .venv/bin/python z2m_devices.py --binds        # only devices with existing binds
    .venv/bin/python z2m_devices.py --health       # include online/offline availability status
    .venv/bin/python z2m_devices.py --json         # JSON output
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

BIND_CLUSTERS = {6: "genOnOff", 8: "genLevelCtrl"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("filter", nargs="?", default="",
                    help="case-insensitive substring filter on friendly name")
    ap.add_argument("--dimmers", action="store_true",
                    help="show only devices that OUTPUT genOnOff+genLevelCtrl (sources)")
    ap.add_argument("--lights",  action="store_true",
                    help="show only devices that INPUT genOnOff+genLevelCtrl (targets)")
    ap.add_argument("--binds",   action="store_true",
                    help="show only devices with existing binds; print bind details")
    ap.add_argument("--health",  action="store_true",
                    help="include availability status (online/offline)")
    ap.add_argument("--json",    action="store_true", help="JSON output")
    ap.add_argument("--host"); ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--user"); ap.add_argument("--password")
    ap.add_argument("--base-topic", default="zigbee2mqtt2")
    args = ap.parse_args()

    cfg         = z2mbind.resolve_config(args)
    bt          = cfg["base_topic"]
    devices_raw = []
    device_avail = {}
    done        = [False]

    def on_connect(c, u, f, rc, p=None):
        c.subscribe(f"{bt}/bridge/devices")
        if args.health:
            c.subscribe(f"{bt}/+/availability")

    def on_message(c, u, msg):
        if msg.topic == f"{bt}/bridge/devices":
            try:
                devices_raw.extend(json.loads(msg.payload.decode()))
                done[0] = True
            except Exception:
                pass
        elif args.health and msg.topic.endswith("/availability"):
            # topic: base/Device Name/availability
            inner = msg.topic[len(bt)+1:]          # "Device Name/availability"
            fn    = inner[: inner.rfind("/")]       # "Device Name"
            try:
                d = json.loads(msg.payload.decode())
                device_avail[fn] = d.get("state", "unknown")
            except Exception:
                pass

    if hasattr(mqtt, "CallbackAPIVersion"):
        cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="z2m-devices")
    else:
        cl = mqtt.Client(client_id="z2m-devices")
    if cfg.get("user"):
        cl.username_pw_set(cfg["user"], cfg.get("password"))
    cl.on_connect = on_connect
    cl.on_message = on_message
    cl.connect(cfg["host"], cfg["port"], 30)
    cl.loop_start()

    deadline = time.time() + 10
    while not done[0] and time.time() < deadline:
        time.sleep(0.05)

    if args.health:
        time.sleep(1.5)   # let availability retained messages arrive

    cl.loop_stop(); cl.disconnect()

    if not devices_raw:
        sys.exit("No device list received from bridge.")

    filt     = args.filter.lower()
    printed  = 0
    json_out = []

    for d in sorted(devices_raw, key=lambda x: x.get("friendly_name", "")):
        if d.get("type") == "Coordinator":
            continue
        fn   = d.get("friendly_name", d.get("ieee_address", "?"))
        ieee = d.get("ieee_address", "")
        if filt and filt not in fn.lower() and filt not in ieee.lower():
            continue

        eps   = d.get("endpoints") or {}
        manuf = d.get("manufacturer", "")
        model = d.get("model_id", "")
        avail = device_avail.get(fn) if args.health else None

        src_eps  = []
        dst_eps  = []
        has_binds = False
        ep_data  = []

        for ep_id, ep in sorted(eps.items(), key=lambda x: int(x[0])):
            ep_id    = int(ep_id)
            clusters = ep.get("clusters") or {}
            in_ids   = set(z2mbind._cluster_ids(clusters.get("input",  [])))
            out_ids  = set(z2mbind._cluster_ids(clusters.get("output", [])))
            binds    = ep.get("binds") or []

            if ep_id == 242:
                ep_data.append({"ep": ep_id, "green_power": True})
                continue

            bind_list = []
            for b in binds:
                btype = b.get("type")
                cname = z2mbind.CLUSTER_ID_TO_NAME.get(b.get("cluster"),
                                                        str(b.get("cluster")))
                if btype == "endpoint":
                    bind_list.append({"type": "endpoint",
                                      "ieee": b.get("deviceIeeeAddress", "?"),
                                      "ep":   b.get("endpointID", "?"),
                                      "cluster": cname})
                elif btype == "group":
                    bind_list.append({"type": "group",
                                      "group_id": b.get("groupID", "?"),
                                      "cluster": cname})

            if binds:
                has_binds = True

            bind_cids = set(BIND_CLUSTERS)
            if bind_cids.issubset(out_ids):
                src_eps.append(ep_id)
            if bind_cids.issubset(in_ids):
                dst_eps.append(ep_id)

            ep_data.append({"ep": ep_id, "input": sorted(in_ids),
                            "output": sorted(out_ids), "binds": bind_list})

        if args.dimmers and not src_eps:
            continue
        if args.lights and not dst_eps:
            continue
        if args.binds and not has_binds:
            continue

        if args.json:
            json_out.append({
                "friendly_name": fn, "ieee": ieee,
                "manufacturer": manuf, "model": model,
                "availability": avail,
                "src_eps": src_eps, "dst_eps": dst_eps,
                "endpoints": ep_data,
            })
            continue

        # --- text output ---
        avail_tag = ""
        if args.health:
            avail_tag = (f"  [ONLINE]"  if avail == "online"
                         else f"  [OFFLINE]" if avail == "offline"
                         else "  [?]")

        role = []
        if src_eps: role.append(f"DIMMER (--from \"{fn}\")")
        if dst_eps: role.append(f"LIGHT  (--to   \"{fn}\")")

        print(f"\n{fn}{avail_tag}")
        print(f"  ieee={ieee}  {manuf} {model}")
        if role:
            print(f"  {' | '.join(role)}")

        for ep in ep_data:
            if ep.get("green_power"):
                print(f"    ep{ep['ep']}: [Green Power — skip]")
                continue
            in_names  = _cluster_names(ep["input"])
            out_names = _cluster_names(ep["output"])
            bind_strs = []
            for b in ep.get("binds", []):
                if b["type"] == "endpoint":
                    bind_strs.append(
                        f"{b['ieee']}/ep{b['ep']}"
                        f" cluster={b['cluster']}")
                elif b["type"] == "group":
                    bind_strs.append(f"group:{b['group_id']}"
                                     f" cluster={b['cluster']}")
            bind_info = ("  binds=[" + ", ".join(bind_strs) + "]") if bind_strs else ""
            print(f"    ep{ep['ep']}  in={in_names}  out={out_names}{bind_info}")
        printed += 1

    if args.json:
        print(json.dumps(json_out, indent=2))
    elif printed == 0:
        print("No matching devices found.")


def _cluster_names(ids):
    names = [z2mbind.CLUSTER_ID_TO_NAME.get(cid, str(cid)) for cid in sorted(ids)]
    return "[" + ", ".join(names) + "]" if names else "[]"


if __name__ == "__main__":
    main()
