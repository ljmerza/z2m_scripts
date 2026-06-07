#!/usr/bin/env python3
"""
z2mbind — fast, repeatable Zigbee2MQTT dimmer→light binding.

Binds the on/off (genOnOff) and level (genLevelCtrl) clusters from a dimmer to a
list of lights, auto-selecting the best target endpoint on each light (skipping
Green Power / non-matching endpoints).

Usage:
    python z2mbind.py list [--binds]
    python z2mbind.py bind   --from "Kitchen Dimmer" --to "Kitchen Ceiling Sink" ...
    python z2mbind.py unbind --from "Kitchen Dimmer" --to "Kitchen Ceiling Sink"
    python z2mbind.py unbind-all --from "Kitchen Dimmer" [--clusters ...]
    python z2mbind.py preset kitchen [--remove] [--verify] [--dry-run]
    python z2mbind.py preset --all [--dry-run]
    python z2mbind.py audit kitchen
    python z2mbind.py audit --all
    # Global: --json  --force-db
"""

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("paho-mqtt not installed. Run ./setup.sh, then use .venv/bin/python.")

try:
    import yaml
except ImportError:
    yaml = None

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CLUSTER_NAME_TO_ID = {
    "genOnOff": 6,
    "genLevelCtrl": 8,
    "genScenes": 5,
    "genGroups": 4,
    "lightingColorCtrl": 768,
}
CLUSTER_ID_TO_NAME = {v: k for k, v in CLUSTER_NAME_TO_ID.items()}

DEFAULT_CLUSTERS = ["genOnOff", "genLevelCtrl"]
GREEN_POWER_ENDPOINTS = {242}
GREEN_POWER_PROFILE = 0xA1E0

HERE = Path(__file__).resolve().parent
ENV_FILE = HERE.parent / ".env"
PRESETS_FILE = HERE / "presets.yaml"

RESP_TIMEOUT = 15.0
INTER_BIND_DELAY = 1.0
VERIFY_DELAY = 2.0


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_env(path=ENV_FILE):
    env = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def resolve_config(args):
    env = load_env()
    host = args.host or env.get("MQTT_HOST") or "192.168.1.76"
    user = args.user or env.get("MQTT_USER")
    password = args.password or env.get("MQTT_PASSWORD")
    return {
        "host": host,
        "port": args.port,
        "user": user,
        "password": password,
        "base_topic": args.base_topic,
    }


# ---------------------------------------------------------------------------
# z2m client
# ---------------------------------------------------------------------------

class Z2M:
    def __init__(self, cfg):
        self.cfg = cfg
        self.base = cfg["base_topic"]
        self.devices = None
        self._groups = None
        self._responses = {}
        self._devices_ready = False
        self._groups_ready = False
        self._wake_watch = {}
        self._wake_callbacks = {}

        client_id = f"z2mbind-{uuid.uuid4().hex[:8]}"
        if hasattr(mqtt, "CallbackAPIVersion"):
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                      client_id=client_id)
        else:
            self.client = mqtt.Client(client_id=client_id)
        if cfg.get("user"):
            self.client.username_pw_set(cfg["user"], cfg.get("password"))
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code != 0:
            return
        client.subscribe(f"{self.base}/bridge/devices")
        client.subscribe(f"{self.base}/bridge/groups")
        client.subscribe(f"{self.base}/bridge/response/device/bind")
        client.subscribe(f"{self.base}/bridge/response/device/unbind")
        client.subscribe(f"{self.base}/bridge/event")
        for wt in self._wake_watch:
            client.subscribe(f"{self.base}/{wt}")

    def _on_message(self, client, userdata, msg):
        topic = msg.topic
        try:
            payload = json.loads(msg.payload.decode())
        except (ValueError, UnicodeDecodeError):
            return
        if topic == f"{self.base}/bridge/devices":
            self.devices = self._index_devices(payload)
            self._devices_ready = True
        elif topic == f"{self.base}/bridge/groups":
            self._groups = payload
            self._groups_ready = True
        elif topic.startswith(f"{self.base}/bridge/response/device/"):
            txn = payload.get("transaction")
            if txn is not None:
                self._responses[txn] = payload
        elif topic == f"{self.base}/bridge/event":
            ieee = (payload.get("data") or {}).get("ieee_address")
            if ieee and ieee in self._wake_callbacks:
                for cb in self._wake_callbacks[ieee]:
                    cb()
        else:
            for fn, ieee in self._wake_watch.items():
                if topic == f"{self.base}/{fn}" and ieee in self._wake_callbacks:
                    for cb in self._wake_callbacks[ieee]:
                        cb()

    def connect(self):
        self.client.connect(self.cfg["host"], self.cfg["port"], keepalive=30)
        self.client.loop_start()

    def disconnect(self):
        self.client.loop_stop()
        self.client.disconnect()

    def wait_for_devices(self, timeout=10.0, force_db=False):
        if force_db:
            self.devices = self._load_db_fallback()
            self._devices_ready = self.devices is not None
            return self._devices_ready
        deadline = time.time() + timeout
        while not self._devices_ready and time.time() < deadline:
            time.sleep(0.05)
        if not self._devices_ready:
            self.devices = self._load_db_fallback()
        return self.devices is not None

    def wait_for_groups(self, timeout=5.0):
        deadline = time.time() + timeout
        while not self._groups_ready and time.time() < deadline:
            time.sleep(0.05)
        return self._groups_ready

    def refresh_devices(self, timeout=5.0):
        """Force re-fetch of bridge/devices to pick up bind changes."""
        self._devices_ready = False
        self.client.unsubscribe(f"{self.base}/bridge/devices")
        time.sleep(0.1)
        self.client.subscribe(f"{self.base}/bridge/devices")
        deadline = time.time() + timeout
        while not self._devices_ready and time.time() < deadline:
            time.sleep(0.05)
        return self._devices_ready

    # -- inventory ----------------------------------------------------------

    @staticmethod
    def _index_devices(devs):
        index = {}
        for d in devs:
            if d.get("type") == "Coordinator":
                continue
            eps = {}
            for ep_id, ep in (d.get("endpoints") or {}).items():
                clusters = ep.get("clusters") or {}
                eps[int(ep_id)] = {
                    "input":  _cluster_ids(clusters.get("input", [])),
                    "output": _cluster_ids(clusters.get("output", [])),
                    "binds":  ep.get("binds") or [],
                }
            rec = {
                "ieee": d.get("ieee_address"),
                "friendly_name": d.get("friendly_name"),
                "endpoints": eps,
            }
            if rec["friendly_name"]:
                index[rec["friendly_name"]] = rec
            if rec["ieee"]:
                index[rec["ieee"]] = rec
        return index

    def _load_db_fallback(self):
        db = HERE.parent / "volumes" / "zigbee" / "database.db"
        if not db.exists():
            return None
        index = {}
        for line in db.read_text(errors="ignore").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") == "Coordinator" or "ieeeAddr" not in d:
                continue
            eps = {}
            for ep_id, ep in (d.get("endpoints") or {}).items():
                eps[int(ep_id)] = {
                    "input":  list(ep.get("inClusterList") or []),
                    "output": list(ep.get("outClusterList") or []),
                    "binds":  [],
                }
            rec = {"ieee": d["ieeeAddr"], "friendly_name": None, "endpoints": eps}
            index[d["ieeeAddr"]] = rec
        self._merge_friendly_names(index)
        return index

    def _merge_friendly_names(self, index):
        cfg = HERE.parent / "volumes" / "zigbee" / "configuration.yaml"
        if not (yaml and cfg.exists()):
            return
        data = yaml.safe_load(cfg.read_text()) or {}
        for ieee, entry in (data.get("devices") or {}).items():
            fn = (entry or {}).get("friendly_name")
            if ieee in index and fn:
                index[ieee]["friendly_name"] = fn
                index[fn] = index[ieee]

    def resolve(self, name):
        dev = self.devices.get(name)
        if not dev:
            raise KeyError(f"device not found in inventory: {name!r}")
        return dev

    def resolve_group(self, name):
        """Return group id for a group friendly_name or numeric string."""
        for g in (self._groups or []):
            if g.get("friendly_name") == name or str(g.get("id")) == str(name):
                return g.get("id")
        return None

    # -- endpoint selection -------------------------------------------------

    @staticmethod
    def _candidate_endpoints(dev):
        return {ep: info for ep, info in dev["endpoints"].items()
                if ep not in GREEN_POWER_ENDPOINTS}

    def best_dst_endpoint(self, dev, cluster_ids):
        return self._best_endpoint(dev, cluster_ids, "input")

    def best_src_endpoint(self, dev, cluster_ids):
        return self._best_endpoint(dev, cluster_ids, "output")

    def _best_endpoint(self, dev, cluster_ids, direction):
        candidates = self._candidate_endpoints(dev)
        if not candidates:
            raise ValueError(f"{dev.get('friendly_name')}: no bindable endpoints")
        scored = []
        for ep, info in candidates.items():
            have = set(info.get(direction, []))
            matched = len(have & set(cluster_ids))
            scored.append((matched, -ep, ep))
        scored.sort(reverse=True)
        best_match, _, best_ep = scored[0]
        if best_match < len(cluster_ids):
            missing = [CLUSTER_ID_TO_NAME.get(c, c)
                       for c in cluster_ids
                       if c not in dev["endpoints"][best_ep].get(direction, [])]
            print(f"  WARN {dev.get('friendly_name')} ep{best_ep} missing "
                  f"{direction} clusters {missing}", file=sys.stderr)
        return best_ep

    # -- bind / unbind ------------------------------------------------------

    def bind(self, from_name, to_name, cluster_names, action="bind",
             dry_run=False, to_is_group=False):
        cluster_ids = [CLUSTER_NAME_TO_ID.get(c, int(c) if str(c).isdigit() else None)
                       for c in cluster_names]
        cluster_ids = [c for c in cluster_ids if c is not None]

        src = self.resolve(from_name)
        src_ep = self.best_src_endpoint(src, cluster_ids)

        if to_is_group:
            dst_desc = f"group:{to_name}"
        else:
            dst = self.resolve(to_name)
            dst_ep = self.best_dst_endpoint(dst, cluster_ids)
            dst_desc = f"{to_name} (ep{dst_ep})"

        payload = {
            "from": from_name,
            "to": to_name,
            "clusters": cluster_names,
            "transaction": uuid.uuid4().hex[:10],
        }
        topic = f"{self.base}/bridge/request/device/{action}"

        if dry_run:
            print(f"  DRY-RUN {action}: {from_name} (ep{src_ep}) -> {dst_desc} "
                  f"{cluster_names}")
            return {"status": "dry-run", "payload": payload}

        self.client.publish(topic, json.dumps(payload))
        r = self._await_response(payload["transaction"])
        if r.get("status") == "timeout":
            payload["transaction"] = uuid.uuid4().hex[:10]
            self.client.publish(topic, json.dumps(payload))
            r = self._await_response(payload["transaction"])
            if r.get("status") != "timeout":
                r["_retried"] = True
        return r

    def bind_parallel(self, items, action="bind"):
        """
        Fire multiple binds concurrently.
        items: list of (from_name, to_name, cluster_names, to_is_group)
        Returns list of (from_name, to_name, status).
        """
        txns = {}
        for from_name, to_name, cluster_names, to_is_group in items:
            payload = {
                "from": from_name,
                "to": to_name,
                "clusters": cluster_names,
                "transaction": uuid.uuid4().hex[:10],
            }
            self.client.publish(
                f"{self.base}/bridge/request/device/{action}",
                json.dumps(payload))
            txns[payload["transaction"]] = (from_name, to_name)

        results = {}
        deadline = time.time() + RESP_TIMEOUT
        while txns and time.time() < deadline:
            for txn, key in list(txns.items()):
                if txn in self._responses:
                    r = self._responses.pop(txn)
                    st = r.get("status", "?")
                    if st == "error":
                        st = f"error: {r.get('error', '?')}"
                    results[key] = st
                    del txns[txn]
            time.sleep(0.05)
        for _, key in txns.items():
            results[key] = "timeout"

        return [(frm, to, results.get((frm, to), "no-response"))
                for frm, to, _, _ in items]

    def _await_response(self, txn, timeout=RESP_TIMEOUT):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if txn in self._responses:
                return self._responses.pop(txn)
            time.sleep(0.05)
        return {"status": "timeout"}

    # -- bind inspection ----------------------------------------------------

    def check_binds(self, dimmer_name, target, cluster_names, to_group=False):
        """
        Returns (bound_clusters, missing_clusters) comparing desired vs actual.
        """
        try:
            dev = self.resolve(dimmer_name)
        except KeyError:
            return [], list(cluster_names)

        cluster_ids = {CLUSTER_NAME_TO_ID[c] for c in cluster_names
                       if c in CLUSTER_NAME_TO_ID}
        found_ids = set()

        if to_group:
            group_id = self.resolve_group(target)
            for ep_id, ep_info in dev["endpoints"].items():
                if ep_id in GREEN_POWER_ENDPOINTS:
                    continue
                for b in ep_info.get("binds", []):
                    if b.get("type") == "group":
                        if group_id is None or b.get("groupID") == group_id:
                            cid = b.get("cluster")
                            if cid in cluster_ids:
                                found_ids.add(cid)
        else:
            try:
                dst = self.resolve(target)
            except KeyError:
                return [], list(cluster_names)
            dst_ieee = dst["ieee"]
            for ep_id, ep_info in dev["endpoints"].items():
                if ep_id in GREEN_POWER_ENDPOINTS:
                    continue
                for b in ep_info.get("binds", []):
                    if b.get("type") == "endpoint":
                        if b.get("deviceIeeeAddress") == dst_ieee:
                            cid = b.get("cluster")
                            if cid in cluster_ids:
                                found_ids.add(cid)

        bound   = [CLUSTER_ID_TO_NAME.get(c, str(c)) for c in found_ids]
        missing = [c for c in cluster_names
                   if CLUSTER_NAME_TO_ID.get(c) not in found_ids]
        return bound, missing

    def get_all_binds(self, dimmer_name):
        """
        Return all current binds from a dimmer as a list of dicts.
        """
        try:
            dev = self.resolve(dimmer_name)
        except KeyError:
            return []
        ieee_to_fn = {d["ieee"]: n for n, d in self.devices.items()
                      if d.get("ieee") and d.get("friendly_name") == n}
        group_id_to_name = {g.get("id"): g.get("friendly_name", str(g.get("id")))
                            for g in (self._groups or []) if g.get("id") is not None}

        results = []
        for ep_id, ep_info in dev["endpoints"].items():
            if ep_id in GREEN_POWER_ENDPOINTS:
                continue
            for b in ep_info.get("binds", []):
                btype = b.get("type")
                cid   = b.get("cluster")
                cname = CLUSTER_ID_TO_NAME.get(cid, str(cid))
                if btype == "endpoint":
                    ieee   = b.get("deviceIeeeAddress", "?")
                    target = ieee_to_fn.get(ieee, ieee)
                    results.append({"target": target, "cluster": cname,
                                    "to_group": False, "ep": ep_id})
                elif btype == "group":
                    gid    = b.get("groupID")
                    target = group_id_to_name.get(gid, f"group:{gid}")
                    results.append({"target": target, "cluster": cname,
                                    "to_group": True, "ep": ep_id})
        return results

    # -- sleepy dimmer wakeup -----------------------------------------------

    def watch_for_wakeup(self, from_name):
        dev  = self.resolve(from_name)
        ieee = dev["ieee"]
        self._wake_watch[from_name] = ieee
        try:
            self.client.subscribe(f"{self.base}/{from_name}")
        except Exception:
            pass
        return ieee

    def bind_on_wakeup(self, from_name, to_names, cluster_names,
                       action="bind", wait_timeout=120):
        ieee    = self.watch_for_wakeup(from_name)
        pending = list(to_names)
        results = {}
        last_wake = [None]
        fired     = [False]

        def _fire():
            fired[0]     = True
            last_wake[0] = time.time()
            still = [t for t in pending
                     if results.get(t) not in ("ok",)]
            if not still:
                return
            print(f"  ** dimmer awake — firing {len(still)} bind(s) now", flush=True)
            txns = {}
            for t in still:
                payload = {
                    "from": from_name, "to": t,
                    "clusters": cluster_names,
                    "transaction": uuid.uuid4().hex[:10],
                }
                self.client.publish(
                    f"{self.base}/bridge/request/device/{action}",
                    json.dumps(payload))
                txns[payload["transaction"]] = t

            deadline = time.time() + RESP_TIMEOUT
            while txns and time.time() < deadline:
                for txn, tgt in list(txns.items()):
                    if txn in self._responses:
                        r  = self._responses.pop(txn)
                        st = r.get("status", "?")
                        if st == "error":
                            st = f"error: {r.get('error', '?')}"
                        results[tgt] = st
                        mark = "OK " if st == "ok" else "!! "
                        print(f"  {mark} {from_name} -> {tgt}: {st}", flush=True)
                        del txns[txn]
                time.sleep(0.05)
            for _, tgt in txns.items():
                results[tgt] = "timeout"
                print(f"  !!  {from_name} -> {tgt}: timeout", flush=True)

        if ieee not in self._wake_callbacks:
            self._wake_callbacks[ieee] = []
        self._wake_callbacks[ieee].append(_fire)

        print(f"Waiting for {from_name} to wake up — rotate/press it now...",
              flush=True)
        deadline = time.time() + wait_timeout
        while time.time() < deadline:
            if not [t for t in to_names if results.get(t) not in ("ok",)]:
                break
            if fired[0] and last_wake[0] and (time.time() - last_wake[0]) > 30:
                print("  (still waiting for next wakeup — keep rotating...)", flush=True)
                last_wake[0] = time.time()
            time.sleep(0.2)

        self._wake_callbacks[ieee].remove(_fire)
        return [(from_name, t, results.get(t, "no-response")) for t in to_names]


def _cluster_ids(clusters):
    out = []
    for c in clusters:
        if isinstance(c, int):
            out.append(c)
        elif c in CLUSTER_NAME_TO_ID:
            out.append(CLUSTER_NAME_TO_ID[c])
    return out


# ---------------------------------------------------------------------------
# Preset helpers
# ---------------------------------------------------------------------------

def _load_presets():
    if yaml is None:
        sys.exit("pyyaml not installed (needed for presets). Run ./setup.sh.")
    if not PRESETS_FILE.exists():
        sys.exit(f"no presets file: {PRESETS_FILE}")
    return yaml.safe_load(PRESETS_FILE.read_text()) or {}


def _parse_dimmers(raw_dimmers, default_clusters):
    """
    Each entry is either a plain string or {name: ..., clusters: [...]}.
    Returns list of (name, clusters).
    """
    result = []
    for d in raw_dimmers:
        if isinstance(d, str):
            result.append((d, default_clusters))
        elif isinstance(d, dict):
            result.append((d["name"], d.get("clusters", default_clusters)))
    return result


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_list(z2m, args):
    clusters = [CLUSTER_NAME_TO_ID[c] for c in DEFAULT_CLUSTERS]
    names    = sorted(n for n, d in z2m.devices.items()
                      if d["friendly_name"] == n)
    json_out = []
    for name in names:
        dev      = z2m.devices[name]
        all_binds = z2m.get_all_binds(name)
        if getattr(args, 'binds', False) and not all_binds:
            continue

        if getattr(args, 'json', False):
            rec = {"name": name, "ieee": dev["ieee"],
                   "endpoints": sorted(dev["endpoints"]), "binds": all_binds}
            try:
                rec["dst_ep"] = z2m.best_dst_endpoint(dev, clusters)
            except Exception:
                pass
            json_out.append(rec)
            continue

        eps  = ", ".join(f"ep{e}" for e in sorted(dev["endpoints"]))
        line = f"{name:<32} {dev['ieee']:<22} [{eps}]"
        try:
            line += f"  dst->ep{z2m.best_dst_endpoint(dev, clusters)}"
        except Exception:
            pass
        print(line)
        if getattr(args, 'binds', False):
            for b in all_binds:
                suffix = " (group)" if b["to_group"] else ""
                print(f"    bind ep{b['ep']} -> {b['target']}{suffix}"
                      f"  cluster={b['cluster']}")

    if getattr(args, 'json', False):
        print(json.dumps(json_out, indent=2))


def _do_binds(z2m, dimmer, targets, clusters, action, dry_run, to_group):
    if dry_run:
        results = []
        for t in targets:
            try:
                r      = z2m.bind(dimmer, t, clusters, action=action,
                                  dry_run=True, to_is_group=to_group)
                status = r.get("status", "?")
            except Exception as e:
                status = f"error: {e}"
            results.append((dimmer, t, status))
        return results

    if to_group:
        # Fire all group binds in parallel (groups aren't sleepy)
        items = [(dimmer, t, clusters, True) for t in targets]
        return z2m.bind_parallel(items, action=action)

    return z2m.bind_on_wakeup(dimmer, targets, clusters, action=action)


def _verify_binds(z2m, results, clusters, to_group):
    print(f"\nVerifying bind state (waiting {VERIFY_DELAY:.0f}s for z2m to update)...",
          flush=True)
    time.sleep(VERIFY_DELAY)
    if not z2m.refresh_devices(timeout=5.0):
        print("  WARN: could not refresh device inventory for verification")
        return
    z2m.wait_for_groups(timeout=3.0)
    for frm, to, op_status in results:
        if op_status == "dry-run":
            continue
        bound, missing = z2m.check_binds(frm, to, clusters, to_group=to_group)
        if missing:
            print(f"  MISSING {frm} -> {to}: {missing}")
        else:
            print(f"  OK      {frm} -> {to}: {bound}")


def cmd_bind(z2m, args, action="bind"):
    results = _do_binds(z2m, args.from_, args.to, args.clusters,
                        action, args.dry_run, args.group)
    _print_results(results, action, getattr(args, 'json', False))
    if getattr(args, 'verify', False):
        _verify_binds(z2m, results, args.clusters,
                      to_group=getattr(args, 'group', False))


def cmd_unbind_all(z2m, args):
    dimmer = args.from_
    print(f"Reading current binds for '{dimmer}'...", flush=True)
    z2m.wait_for_groups(timeout=5.0)
    all_binds = z2m.get_all_binds(dimmer)
    if not all_binds:
        print("  No binds found.")
        return

    # Group by (target, to_group) → set of clusters
    by_target = {}
    for b in all_binds:
        key = (b["target"], b["to_group"])
        by_target.setdefault(key, set()).add(b["cluster"])

    clusters_filter = set(args.clusters) if args.clusters else None
    results = []
    for (target, to_group), cluster_set in sorted(by_target.items()):
        cluster_list = [c for c in cluster_set
                        if c in CLUSTER_NAME_TO_ID          # skip unknown clusters
                        and (clusters_filter is None or c in clusters_filter)]
        if not cluster_list:
            continue
        if args.dry_run:
            suffix = " (group)" if to_group else ""
            print(f"  DRY-RUN unbind: {dimmer} -> {target}{suffix} {cluster_list}")
            results.append((dimmer, target, "dry-run"))
            continue
        try:
            r      = z2m.bind(dimmer, target, cluster_list, action="unbind",
                              to_is_group=to_group)
            status = r.get("status", "?")
            if status == "error":
                status = f"error: {r.get('error', '?')}"
        except Exception as e:
            status = f"error: {e}"
        results.append((dimmer, target, status))
        time.sleep(INTER_BIND_DELAY)

    _print_results(results, "unbind", getattr(args, 'json', False))

    if getattr(args, 'verify', False) and results:
        print("\nPost-unbind verification:", flush=True)
        time.sleep(VERIFY_DELAY)
        z2m.refresh_devices(timeout=5.0)
        remaining = z2m.get_all_binds(dimmer)
        if remaining:
            print(f"  WARN: {len(remaining)} bind(s) still present:")
            for b in remaining:
                print(f"    ep{b['ep']} -> {b['target']}  cluster={b['cluster']}")
        else:
            print("  OK: no binds remain.")


def cmd_audit(z2m, args):
    presets = _load_presets()
    z2m.wait_for_groups(timeout=5.0)

    names = list(presets.keys()) if getattr(args, 'all', False) else [args.name]
    all_rows = []
    for name in names:
        if name not in presets:
            print(f"unknown preset {name!r}. Have: {', '.join(presets)}")
            continue
        p        = presets[name]
        clusters = p.get("clusters", DEFAULT_CLUSTERS)
        raw_dim  = p["dimmers"]
        lights   = p.get("lights", [])
        group    = p.get("group")

        print(f"\nAudit: preset '{name}' ({'group' if group else 'per-light'})")
        preset_ok = True

        for dimmer_name, dimmer_clusters in _parse_dimmers(raw_dim, clusters):
            targets = [(group, True)] if group else [(l, False) for l in lights]
            for target, to_group in targets:
                try:
                    bound, missing = z2m.check_binds(
                        dimmer_name, target, dimmer_clusters, to_group=to_group)
                except Exception as e:
                    bound, missing = [], [f"error:{e}"]
                status = "OK" if not missing else "MISSING"
                if missing:
                    preset_ok = False
                suffix = " (group)" if to_group else ""
                mark   = "OK " if status == "OK" else "!! "
                print(f"  {mark} {dimmer_name} -> {target}{suffix}: "
                      f"bound={bound} missing={missing}")
                all_rows.append({"preset": name, "dimmer": dimmer_name,
                                 "target": target + suffix,
                                 "bound": bound, "missing": missing, "ok": not missing})
        print(f"  {'All binds present.' if preset_ok else 'Some binds MISSING.'}")

    if getattr(args, 'json', False):
        print(json.dumps(all_rows, indent=2))


def cmd_preset(z2m, args):
    presets = _load_presets()
    names   = list(presets.keys()) if getattr(args, 'all', False) else [args.name]
    action  = "unbind" if getattr(args, 'remove', False) else "bind"

    all_results   = []
    last_clusters = DEFAULT_CLUSTERS
    last_group    = None

    for name in names:
        if name not in presets:
            print(f"unknown preset {name!r}. Have: {', '.join(presets)}")
            continue
        p = presets[name]

        default_clusters = args.clusters or p.get("clusters", DEFAULT_CLUSTERS)
        lights           = args.lights   or p["lights"]
        group            = (None if getattr(args, 'no_group', False)
                            else (getattr(args, 'group', None) or p.get("group")))
        raw_dimmers      = args.dimmers or p["dimmers"]
        last_group       = group

        print(f"\nPreset '{name}' [{action}]")
        print(f"  clusters : {default_clusters}")
        if group:
            print(f"  target   : group '{group}'")
        else:
            print(f"  lights   : {lights}")

        for dimmer_name, dimmer_clusters in _parse_dimmers(raw_dimmers, default_clusters):
            last_clusters = dimmer_clusters
            print(f"  dimmer   : {dimmer_name}  clusters={dimmer_clusters}")
            targets = [group] if group else lights
            to_grp  = bool(group)
            all_results += _do_binds(z2m, dimmer_name, targets, dimmer_clusters,
                                     action, args.dry_run, to_grp)

    _print_results(all_results, action, getattr(args, 'json', False))

    if getattr(args, 'verify', False) and not getattr(args, 'all', False):
        _verify_binds(z2m, all_results, last_clusters, to_group=bool(last_group))


def _print_results(results, action, as_json=False):
    if as_json:
        out = [{"from": f, "to": t, "status": s} for f, t, s in results]
        print(json.dumps({"action": action, "results": out}, indent=2))
        return
    print(f"\n{action} results:")
    ok = 0
    for frm, to, status in results:
        mark = "OK " if status in ("ok", "dry-run") else "!! "
        ok  += status in ("ok", "dry-run")
        print(f"  {mark} {frm} -> {to}: {status}")
    print(f"\n{ok}/{len(results)} succeeded.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(description="Zigbee2MQTT dimmer→light binder")
    p.add_argument("--host")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--user")
    p.add_argument("--password")
    p.add_argument("--base-topic", default="zigbee2mqtt2")
    p.add_argument("--json",     action="store_true",
                   help="output JSON instead of human-readable text")
    p.add_argument("--force-db", action="store_true",
                   help="skip MQTT inventory; use database.db directly")
    sub = p.add_subparsers(dest="cmd", required=True)

    # list
    pl = sub.add_parser("list", help="list devices and chosen endpoints")
    pl.add_argument("--binds", action="store_true",
                    help="filter to devices with binds and show their details")

    # bind
    pb = sub.add_parser("bind", help="bind a dimmer to one or more lights")
    pb.add_argument("--from", dest="from_", required=True)
    pb.add_argument("--to", nargs="+", required=True)
    pb.add_argument("--clusters", nargs="+", default=DEFAULT_CLUSTERS)
    pb.add_argument("--group", action="store_true")
    pb.add_argument("--dry-run", action="store_true")
    pb.add_argument("--verify",  action="store_true",
                    help="verify bind appeared in bridge/devices after completing")

    # unbind
    pu = sub.add_parser("unbind", help="reverse a bind")
    pu.add_argument("--from", dest="from_", required=True)
    pu.add_argument("--to", nargs="+", required=True)
    pu.add_argument("--clusters", nargs="+", default=DEFAULT_CLUSTERS)
    pu.add_argument("--group", action="store_true")
    pu.add_argument("--dry-run", action="store_true")
    pu.add_argument("--verify",  action="store_true")

    # unbind-all
    pua = sub.add_parser("unbind-all", help="remove all binds from a dimmer")
    pua.add_argument("--from", dest="from_", required=True)
    pua.add_argument("--clusters", nargs="+", default=None,
                     help="limit to these clusters only (default: all)")
    pua.add_argument("--dry-run", action="store_true")
    pua.add_argument("--verify",  action="store_true")

    # preset
    pp = sub.add_parser("preset", help="run a named preset from presets.yaml")
    pp.add_argument("name", nargs="?", help="preset name (omit with --all)")
    pp.add_argument("--all",     action="store_true", help="run all presets")
    pp.add_argument("--remove",  action="store_true", help="unbind instead of bind")
    pp.add_argument("--clusters", nargs="+", metavar="CLUSTER")
    pp.add_argument("--dimmers",  nargs="+", metavar="DIMMER")
    pp.add_argument("--lights",   nargs="+", metavar="LIGHT")
    pp.add_argument("--group",    metavar="GROUP")
    pp.add_argument("--no-group", action="store_true")
    pp.add_argument("--dry-run",  action="store_true")
    pp.add_argument("--verify",   action="store_true")

    # audit
    pa = sub.add_parser("audit",
                        help="compare preset desired state to actual binds")
    pa.add_argument("name", nargs="?", help="preset name (omit with --all)")
    pa.add_argument("--all", action="store_true", help="audit all presets")

    return p


def main():
    args = build_parser().parse_args()

    if args.cmd == "preset" and not getattr(args, 'all', False) and not args.name:
        sys.exit("error: preset requires a name or --all")
    if args.cmd == "audit" and not getattr(args, 'all', False) and not getattr(args, 'name', None):
        sys.exit("error: audit requires a name or --all")

    cfg = resolve_config(args)
    z2m = Z2M(cfg)
    z2m.connect()
    try:
        if not z2m.wait_for_devices(force_db=getattr(args, 'force_db', False)):
            sys.exit("could not load device inventory (MQTT or database.db)")
        if args.cmd == "list":
            z2m.wait_for_groups(timeout=3.0)
            cmd_list(z2m, args)
        elif args.cmd == "bind":
            cmd_bind(z2m, args, action="bind")
        elif args.cmd == "unbind":
            cmd_bind(z2m, args, action="unbind")
        elif args.cmd == "unbind-all":
            cmd_unbind_all(z2m, args)
        elif args.cmd == "preset":
            cmd_preset(z2m, args)
        elif args.cmd == "audit":
            cmd_audit(z2m, args)
    finally:
        z2m.disconnect()


if __name__ == "__main__":
    main()
