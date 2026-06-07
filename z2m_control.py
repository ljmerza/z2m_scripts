#!/usr/bin/env python3
"""
z2m_control — live on/off/dim/color control for Zigbee2MQTT devices and groups.

Publishes to ``<base>/<friendly_name>/set``. The same topic works for an individual
device or a group friendly name; non-light devices (switches, plugs) simply honor
``state`` and ignore brightness/color.

Reuses the MQTT client, config loading, and name/group resolution from z2mbind.py.

Usage:
    python z2m_control.py on     "Kitchen" ["Office Lamp" ...]
    python z2m_control.py off    "Kitchen"
    python z2m_control.py toggle "Kitchen"
    python z2m_control.py dim    "Kitchen" 50              # brightness percent 0-100
    python z2m_control.py temp   "Kitchen" 350            # color temperature, mireds
    python z2m_control.py color  "Office Lamp" --hex #ff8800
    python z2m_control.py color  "Office Lamp" --rgb 255 136 0   # converted to hex
    python z2m_control.py color  "Office Lamp" --xy 0.4 0.4
    python z2m_control.py set    "Kitchen" --raw '{"state":"ON","brightness":200}'

    # Every verb accepts --transition SECONDS.
    # Global: --host --port --user --password --base-topic --json --force --dry-run
"""

import argparse
import json
import sys
import time

try:
    import paho.mqtt.client as mqtt  # noqa: F401  (presence checked here for a clear msg)
except ImportError:
    sys.exit("paho-mqtt not installed. Run ./setup.sh, then use .venv/bin/python.")

from z2mbind import Z2M, resolve_config

# Seconds to let the publish flush over the network before we disconnect.
SETTLE = 0.4


# ---------------------------------------------------------------------------
# Payload construction
# ---------------------------------------------------------------------------

def pct_to_raw(pct):
    """Map a 0-100 brightness percent to z2m's native 0-254 scale."""
    pct = max(0, min(100, pct))
    return round(pct / 100 * 254)


def rgb_to_hex(r, g, b):
    clamp = lambda v: max(0, min(255, v))
    return "#%02x%02x%02x" % (clamp(r), clamp(g), clamp(b))


def build_payload(args):
    """Translate the chosen subcommand + flags into a z2m /set payload dict."""
    cmd = args.cmd
    if cmd == "on":
        payload = {"state": "ON"}
    elif cmd == "off":
        payload = {"state": "OFF"}
    elif cmd == "toggle":
        payload = {"state": "TOGGLE"}
    elif cmd == "dim":
        payload = {"brightness": pct_to_raw(args.level)}
    elif cmd == "temp":
        payload = {"color_temp": args.mireds}
    elif cmd == "color":
        if args.hex:
            payload = {"color": {"hex": args.hex}}
        elif args.rgb:
            payload = {"color": {"hex": rgb_to_hex(*args.rgb)}}
        elif args.xy:
            payload = {"color": {"x": args.xy[0], "y": args.xy[1]}}
        else:
            sys.exit("color requires one of --hex / --rgb / --xy")
    elif cmd == "set":
        try:
            payload = json.loads(args.raw)
        except ValueError as e:
            sys.exit(f"--raw is not valid JSON: {e}")
        if not isinstance(payload, dict):
            sys.exit("--raw must be a JSON object")
    else:  # pragma: no cover - argparse guarantees a known cmd
        sys.exit(f"unknown command {cmd!r}")

    if getattr(args, "transition", None) is not None:
        payload.setdefault("transition", args.transition)
    return payload


# ---------------------------------------------------------------------------
# Target validation
# ---------------------------------------------------------------------------

def is_valid_target(z2m, name):
    """True if name is a known device friendly-name/ieee or a known group."""
    try:
        z2m.resolve(name)
        return True
    except KeyError:
        return z2m.resolve_group(name) is not None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _add_targets(sp):
    sp.add_argument("targets", nargs="+", metavar="NAME",
                    help="device or group friendly name(s)")


def _add_transition(sp):
    sp.add_argument("--transition", type=float, metavar="SEC",
                    help="fade time in seconds")


def build_parser():
    p = argparse.ArgumentParser(
        description="Live on/off/dim/color control for Zigbee2MQTT devices & groups")
    p.add_argument("--host")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--user")
    p.add_argument("--password")
    p.add_argument("--base-topic", default="zigbee2mqtt2")
    p.add_argument("--json", action="store_true", help="output JSON")
    p.add_argument("--force", action="store_true",
                   help="publish even if the name isn't in the device/group inventory")
    p.add_argument("--dry-run", action="store_true",
                   help="print the payload and targets without connecting/publishing")
    sub = p.add_subparsers(dest="cmd", required=True)

    for verb in ("on", "off", "toggle"):
        sp = sub.add_parser(verb, help=f"turn device(s)/group(s) {verb}")
        _add_targets(sp)
        _add_transition(sp)

    pd = sub.add_parser("dim", help="set brightness (percent 0-100)")
    _add_targets(pd)
    pd.add_argument("level", type=int, help="brightness percent 0-100")
    _add_transition(pd)

    pt = sub.add_parser("temp", help="set color temperature in mireds (~153 cool – 500 warm)")
    _add_targets(pt)
    pt.add_argument("mireds", type=int, help="color temperature in mireds")
    _add_transition(pt)

    pc = sub.add_parser("color", help="set color via --hex / --rgb / --xy")
    _add_targets(pc)
    pc.add_argument("--hex", metavar="#RRGGBB", help="hex color, e.g. #ff8800")
    pc.add_argument("--rgb", nargs=3, type=int, metavar=("R", "G", "B"),
                    help="0-255 each; converted to hex client-side")
    pc.add_argument("--xy", nargs=2, type=float, metavar=("X", "Y"),
                    help="CIE 1931 x y, e.g. 0.4 0.4")
    _add_transition(pc)

    ps = sub.add_parser("set", help="publish a raw JSON /set payload")
    _add_targets(ps)
    ps.add_argument("--raw", required=True, metavar="JSON",
                    help="raw z2m /set payload, e.g. '{\"state\":\"ON\"}'")
    _add_transition(ps)

    return p


def main():
    args = build_parser().parse_args()
    payload = build_payload(args)

    if args.dry_run:
        for name in args.targets:
            print(f"  DRY-RUN  {name}/set  {json.dumps(payload)}")
        return

    cfg = resolve_config(args)
    z2m = Z2M(cfg)
    z2m.connect()
    results = []
    try:
        if not z2m.wait_for_devices(force_db=False):
            sys.exit("could not load device inventory over MQTT")
        z2m.wait_for_groups(timeout=3.0)

        for name in args.targets:
            if not args.force and not is_valid_target(z2m, name):
                results.append((name, "unknown"))
                print(f"  SKIP {name!r}: not a known device or group "
                      f"(use --force to send anyway)", file=sys.stderr)
                continue
            z2m.client.publish(f"{z2m.base}/{name}/set", json.dumps(payload))
            results.append((name, "sent"))

        time.sleep(SETTLE)
    finally:
        z2m.disconnect()

    if args.json:
        print(json.dumps({
            "payload": payload,
            "results": [{"target": n, "status": s} for n, s in results],
        }, indent=2))
    else:
        for name, status in results:
            mark = "✓" if status == "sent" else "·"
            print(f"  {mark} {name}: {status}  {json.dumps(payload)}")
        sent = sum(1 for _, s in results if s == "sent")
        print(f"\n{sent}/{len(results)} published.")


if __name__ == "__main__":
    main()
