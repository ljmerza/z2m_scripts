# z2m_bind

Scripts for managing Zigbee device bindings and group membership via Zigbee2MQTT (z2m) over MQTT. A "bind" is a direct device-to-device link that lets a dimmer control lights even when the coordinator is offline.

## Setup

```bash
./setup.sh                      # creates .venv, installs paho-mqtt + pyyaml
```

Broker credentials are read from `../.env` (`MQTT_HOST`, `MQTT_USER`, `MQTT_PASSWORD`). Default broker: `192.168.1.76:1883`, base topic: `zigbee2mqtt2`. See `.env.example` for the expected format — copy it to `../.env` and fill in your values.

## Scripts

### `z2mbind.py` — core binding tool

Binds dimmer output clusters (`genOnOff`=6, `genLevelCtrl`=8) to light input endpoints, auto-selecting the correct target endpoint (skips Green Power ep242, prefers ep11 on Hue lights).

Sleepy dimmers (Lutron Aurora): the script waits for the dimmer to wake up (detected via MQTT publish), then fires all binds immediately. Rotate/press the dimmer when prompted. Bind requests retry once automatically on timeout.

```bash
# List devices
.venv/bin/python z2mbind.py list
.venv/bin/python z2mbind.py list --binds           # only devices with binds, print bind details

# Bind / unbind
.venv/bin/python z2mbind.py bind --from "Kitchen Dimmer" --to "Kitchen Ceiling Sink" "Kitchen Ceiling Fridge"
.venv/bin/python z2mbind.py bind --from "Kitchen Dimmer" --to "Kitchen" --group
.venv/bin/python z2mbind.py bind --from "Kitchen Dimmer" --to "Kitchen" --group --verify
.venv/bin/python z2mbind.py unbind --from "Kitchen Dimmer" --to "Kitchen Ceiling Sink"
.venv/bin/python z2mbind.py unbind-all --from "Kitchen Dimmer"          # remove all binds
.venv/bin/python z2mbind.py unbind-all --from "Kitchen Dimmer" --verify

# Presets
.venv/bin/python z2mbind.py preset kitchen
.venv/bin/python z2mbind.py preset kitchen --group Kitchen
.venv/bin/python z2mbind.py preset kitchen --dry-run
.venv/bin/python z2mbind.py preset kitchen --remove    # unbind the preset
.venv/bin/python z2mbind.py preset kitchen --verify    # verify binds appeared after completing
.venv/bin/python z2mbind.py preset --all               # run every preset

# Audit (compare desired state to actual binds)
.venv/bin/python z2mbind.py audit kitchen
.venv/bin/python z2mbind.py audit --all

# Global flags (any subcommand)
.venv/bin/python z2mbind.py --json list               # JSON output
.venv/bin/python z2mbind.py --force-db list           # use database.db, skip MQTT inventory
```

Per-dimmer cluster overrides are supported in `presets.yaml` — a dimmer entry can be a
dict with `{name: "...", clusters: [...]}` instead of a plain string.

### `z2m_groups.py` — group membership

Add/remove lights from z2m groups. Group membership is required for a group-bound dimmer to actually control a light.

```bash
.venv/bin/python z2m_groups.py list
.venv/bin/python z2m_groups.py list "Kitchen"
.venv/bin/python z2m_groups.py add "Kitchen" "Kitchen Ceiling Fridge" "Kitchen Ceiling Sink"
.venv/bin/python z2m_groups.py remove "Kitchen" "Kitchen Ceiling Fridge"
.venv/bin/python z2m_groups.py preset kitchen          # add all preset lights to their group
.venv/bin/python z2m_groups.py preset kitchen --remove
.venv/bin/python z2m_groups.py audit kitchen           # compare preset to actual members
.venv/bin/python z2m_groups.py audit --all             # audit every preset with a group
.venv/bin/python z2m_groups.py --json audit kitchen    # JSON output
```

### `z2m_devices.py` — device inspection

Shows devices with their endpoints, cluster lists, and existing binds. Useful for finding friendly names and verifying bind state.

```bash
.venv/bin/python z2m_devices.py               # all devices
.venv/bin/python z2m_devices.py kitchen        # filter by name
.venv/bin/python z2m_devices.py --dimmers      # only dimmer-capable devices
.venv/bin/python z2m_devices.py --lights       # only light-capable devices
.venv/bin/python z2m_devices.py --binds        # only devices with existing binds
.venv/bin/python z2m_devices.py --health       # show online/offline availability status
.venv/bin/python z2m_devices.py --json         # JSON output
```

### `z2m_bind_on_join.py` — bind at pair time

Fires a bind the instant a device joins/announces. Use when pairing a new/replaced sleepy dimmer — catches the brief awake window right after interview.

```bash
.venv/bin/python z2m_bind_on_join.py \
    --ieee 0xffff000fe7fc9e05 \
    --from "Kitchen Pantry Dimmer" \
    --to "Kitchen" --group
# then immediately pair the device in z2m
```

### `z2m_rejoin.py` — remove and re-pair a device

Removes a device, waits for it to rejoin, renames it, and optionally re-adds it to groups. Use when replacing a dead bulb.

```bash
.venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle" \
    --rename "Kitchen Ceiling Middle" \
    --groups "Kitchen"
# or use --preset to look up groups automatically from presets.yaml:
.venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle" \
    --rename "Kitchen Ceiling Middle" \
    --preset kitchen
```

### `z2m_control.py` — live on/off/dim/color control

Publishes to `<base>/<name>/set` for a device **or** a group friendly-name (same topic). Reuses `Z2M` + `resolve_config` from `z2mbind.py`; targets are validated against live inventory (`--force` to bypass). Brightness is percent 0-100 (mapped to z2m's 0-254). `--rgb` is converted to hex client-side, so only `hex`/`x`/`y` color forms reach z2m. Every verb takes `--transition SEC`; `--dry-run` prints the payload without connecting.

```bash
.venv/bin/python z2m_control.py on "Kitchen"
.venv/bin/python z2m_control.py off "Office Lamp" "Desk Light"
.venv/bin/python z2m_control.py toggle "Kitchen"
.venv/bin/python z2m_control.py dim "Kitchen" 50              # percent
.venv/bin/python z2m_control.py temp "Kitchen" 350           # mireds
.venv/bin/python z2m_control.py color "Office Lamp" --hex "#ff8800"   # or --rgb R G B / --xy X Y
.venv/bin/python z2m_control.py set "Kitchen" --raw '{"state":"ON","brightness":200}'
```

## Presets (`presets.yaml`)

The `kitchen` preset binds 3 dimmers to 6 ceiling lights via the "Kitchen" group. The `group` field in a preset means `preset` defaults to group mode.

```bash
.venv/bin/python z2mbind.py preset kitchen             # binds each dimmer -> Kitchen group
.venv/bin/python z2mbind.py preset kitchen --no-group  # per-light instead
```

## Key design notes

- **Endpoint auto-selection**: Hue LCD006 lights have ep11 (real light) and ep242 (Green Power stub). The tool always skips ep242 and picks ep11.
- **Idempotent**: re-binding is harmless; z2m silently overwrites.
- **Bind vs group**: binding a dimmer directly to a group (1 bind/dimmer) is preferred over per-light (N binds/dimmer) — less load on battery dimmers and atomic dimming.
- **Inventory source**: reads retained `zigbee2mqtt2/bridge/devices`; falls back to `../volumes/zigbee/database.db` if MQTT is unavailable.
- **No z2m config mutations**: all changes go through MQTT bridge requests; `database.db` is never written directly.
