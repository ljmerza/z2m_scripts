#!/usr/bin/env python3
"""
z2m_groups — manage Zigbee2MQTT group membership.

Add/remove devices from groups, list current members, audit preset membership.

Usage:
    .venv/bin/python z2m_groups.py list
    .venv/bin/python z2m_groups.py list "Kitchen"
    .venv/bin/python z2m_groups.py add "Kitchen" "Kitchen Ceiling Fridge" "Kitchen Ceiling Sink" ...
    .venv/bin/python z2m_groups.py remove "Kitchen" "Kitchen Ceiling Fridge"
    .venv/bin/python z2m_groups.py preset kitchen          # add all preset lights to their group
    .venv/bin/python z2m_groups.py preset kitchen --remove # remove them
    .venv/bin/python z2m_groups.py preset kitchen --dry-run
    .venv/bin/python z2m_groups.py audit kitchen           # compare preset to actual members
    .venv/bin/python z2m_groups.py audit --all             # audit every preset with a group
    # Global: --json
"""

import argparse, json, sys, time, uuid
from pathlib import Path

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("paho-mqtt not installed. Run ./setup.sh first.")

try:
    import yaml
except ImportError:
    yaml = None

import z2mbind

HERE         = Path(__file__).resolve().parent
PRESETS_FILE = HERE / "presets.yaml"
RESP_TIMEOUT = 15.0


def _load_presets():
    if yaml is None:
        sys.exit("pyyaml not installed. Run ./setup.sh.")
    if not PRESETS_FILE.exists():
        sys.exit(f"No presets file: {PRESETS_FILE}")
    return yaml.safe_load(PRESETS_FILE.read_text()) or {}


class Z2MGroups:
    def __init__(self, cfg):
        self.cfg  = cfg
        self.base = cfg["base_topic"]
        self._responses    = {}
        self._groups       = None
        self._groups_ready = False

        client_id = f"z2mgroups-{uuid.uuid4().hex[:8]}"
        if hasattr(mqtt, "CallbackAPIVersion"):
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                      client_id=client_id)
        else:
            self.client = mqtt.Client(client_id=client_id)
        if cfg.get("user"):
            self.client.username_pw_set(cfg["user"], cfg.get("password"))
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def _on_connect(self, c, u, f, rc, p=None):
        if rc != 0:
            return
        c.subscribe(f"{self.base}/bridge/groups")
        c.subscribe(f"{self.base}/bridge/response/group/members/add")
        c.subscribe(f"{self.base}/bridge/response/group/members/remove")

    def _on_message(self, c, u, msg):
        try:
            d = json.loads(msg.payload.decode())
        except Exception:
            return
        t = msg.topic
        if t == f"{self.base}/bridge/groups":
            self._groups       = d
            self._groups_ready = True
        elif "/bridge/response/group/members/" in t:
            txn = d.get("transaction")
            if txn:
                self._responses[txn] = d

    def connect(self):
        self.client.connect(self.cfg["host"], self.cfg["port"], keepalive=30)
        self.client.loop_start()

    def disconnect(self):
        self.client.loop_stop()
        self.client.disconnect()

    def wait_for_groups(self, timeout=10.0):
        deadline = time.time() + timeout
        while not self._groups_ready and time.time() < deadline:
            time.sleep(0.05)
        return self._groups_ready

    def _await(self, txn, timeout=RESP_TIMEOUT):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if txn in self._responses:
                return self._responses.pop(txn)
            time.sleep(0.05)
        return {"status": "timeout"}

    def group_members(self, group_name):
        for g in (self._groups or []):
            if (g.get("friendly_name") == group_name
                    or str(g.get("id")) == str(group_name)):
                return [m.get("friendly_name") or m.get("ieee_address")
                        for m in g.get("members", [])]
        return None

    def modify(self, action, group, device, endpoint=None, dry_run=False):
        payload = {"group": group, "device": device}
        if endpoint:
            payload["device"] = f"{device}/{endpoint}"
        txn                  = uuid.uuid4().hex[:10]
        payload["transaction"] = txn
        topic = f"{self.base}/bridge/request/group/members/{action}"
        if dry_run:
            print(f"  DRY-RUN {action}: {device} "
                  f"{'to' if action == 'add' else 'from'} group:{group}")
            return {"status": "dry-run"}
        self.client.publish(topic, json.dumps(payload))
        return self._await(txn)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_list(z, args):
    groups = z._groups or []
    target = getattr(args, "group", None)
    if getattr(args, "json", False):
        out = []
        for g in sorted(groups, key=lambda x: x.get("friendly_name", "")):
            name = g.get("friendly_name", f"group:{g.get('id')}")
            if target and target.lower() not in name.lower():
                continue
            out.append({"name": name, "id": g.get("id"),
                        "members": [{"friendly_name": m.get("friendly_name"),
                                     "endpoint": m.get("endpoint")}
                                    for m in g.get("members", [])]})
        print(json.dumps(out, indent=2))
        return
    for g in sorted(groups, key=lambda x: x.get("friendly_name", "")):
        name = g.get("friendly_name", f"group:{g.get('id')}")
        if target and target.lower() not in name.lower():
            continue
        members = g.get("members", [])
        print(f"\n{name} (id={g.get('id')}, {len(members)} members)")
        for m in members:
            ep = m.get("endpoint", "?")
            fn = m.get("friendly_name") or m.get("ieee_address", "?")
            print(f"  {fn} /ep{ep}")


def cmd_modify(z, args, action):
    results = []
    for device in args.devices:
        r      = z.modify(action, args.group, device, dry_run=args.dry_run)
        status = r.get("status", "?")
        if status == "error":
            status = f"error: {r.get('error', '?')}"
        results.append((device, status))
    _print_results(action, results, getattr(args, "json", False))


def cmd_preset(z, args):
    presets = _load_presets()
    if args.name not in presets:
        sys.exit(f"Unknown preset {args.name!r}. Have: {', '.join(presets)}")
    p      = presets[args.name]
    group  = p.get("group")
    if not group:
        sys.exit(f"Preset {args.name!r} has no 'group' field in presets.yaml")
    action  = "remove" if args.remove else "add"
    results = []
    for device in p["lights"]:
        r      = z.modify(action, group, device, dry_run=args.dry_run)
        status = r.get("status", "?")
        if status == "error":
            status = f"error: {r.get('error', '?')}"
        results.append((device, status))
        time.sleep(0.3)
    _print_results(f"{action} (preset '{args.name}' -> group '{group}')",
                   results, getattr(args, "json", False))


def cmd_audit(z, args):
    presets = _load_presets()
    names   = list(presets.keys()) if getattr(args, "all", False) else [args.name]
    all_out = []
    for name in names:
        if name not in presets:
            print(f"unknown preset {name!r}. Have: {', '.join(presets)}")
            continue
        p     = presets[name]
        group = p.get("group")
        if not group:
            print(f"preset {name!r} has no 'group' field, skipping")
            continue

        expected = set(p.get("lights", []))
        actual   = set(z.group_members(group) or [])
        missing  = sorted(expected - actual)
        extra    = sorted(actual - expected)
        present  = sorted(expected & actual)

        print(f"\nAudit: preset '{name}' -> group '{group}'")
        for light in present:
            print(f"  OK  {light}")
        for light in missing:
            print(f"  !!  {light}  [missing from group]")
        for light in extra:
            print(f"  ??  {light}  [in group but not in preset]")
        summary = ("OK" if not missing else
                   f"{len(missing)} missing, {len(extra)} extra")
        print(f"  {summary}")

        all_out.append({"preset": name, "group": group,
                        "present": present, "missing": missing, "extra": extra})

    if getattr(args, "json", False):
        print(json.dumps(all_out, indent=2))


def _print_results(label, results, as_json=False):
    if as_json:
        print(json.dumps([{"device": d, "status": s} for d, s in results], indent=2))
        return
    print(f"\n{label} results:")
    ok = 0
    for dev, st in results:
        mark  = "OK " if st in ("ok", "dry-run") else "!! "
        ok   += st in ("ok", "dry-run")
        print(f"  {mark} {dev}: {st}")
    print(f"\n{ok}/{len(results)} succeeded.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(description="Zigbee2MQTT group membership manager")
    p.add_argument("--host"); p.add_argument("--port", type=int, default=1883)
    p.add_argument("--user"); p.add_argument("--password")
    p.add_argument("--base-topic", default="zigbee2mqtt2")
    p.add_argument("--json", action="store_true", help="JSON output")
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("list", help="list groups and their members")
    pl.add_argument("group", nargs="?", help="filter by group name")

    pa = sub.add_parser("add", help="add device(s) to a group")
    pa.add_argument("group")
    pa.add_argument("devices", nargs="+")
    pa.add_argument("--dry-run", action="store_true")

    pr = sub.add_parser("remove", help="remove device(s) from a group")
    pr.add_argument("group")
    pr.add_argument("devices", nargs="+")
    pr.add_argument("--dry-run", action="store_true")

    pp = sub.add_parser("preset", help="add/remove all preset lights to/from their group")
    pp.add_argument("name")
    pp.add_argument("--remove",  action="store_true")
    pp.add_argument("--dry-run", action="store_true")

    pau = sub.add_parser("audit",
                         help="compare preset expected members to actual group members")
    pau.add_argument("name", nargs="?", help="preset name (omit with --all)")
    pau.add_argument("--all", action="store_true", help="audit all presets with a group")

    return p


def main():
    args = build_parser().parse_args()

    if args.cmd == "audit":
        if not getattr(args, "all", False) and not getattr(args, "name", None):
            sys.exit("error: audit requires a name or --all")

    cfg = z2mbind.resolve_config(args)
    z   = Z2MGroups(cfg)
    z.connect()
    try:
        if not z.wait_for_groups():
            sys.exit("Could not load groups from bridge.")
        if args.cmd == "list":
            cmd_list(z, args)
        elif args.cmd == "add":
            cmd_modify(z, args, "add")
        elif args.cmd == "remove":
            cmd_modify(z, args, "remove")
        elif args.cmd == "preset":
            cmd_preset(z, args)
        elif args.cmd == "audit":
            cmd_audit(z, args)
    finally:
        z.disconnect()


if __name__ == "__main__":
    main()
