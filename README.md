# z2m_bind

Scripts for managing Zigbee device bindings and group membership via
[Zigbee2MQTT](https://www.zigbee2mqtt.io/) over MQTT.

A **bind** is a direct device-to-device link stored on the dimmer itself. Once bound,
the dimmer controls the lights even if the coordinator or home assistant is offline.

---

## How it works

```
Dimmer ──bind──► Light (device-to-device, works offline)
Dimmer ──bind──► Group ──► [Light 1, Light 2, …]  (one bind, atomic dimming)
```

z2m exposes binding over MQTT (`bridge/request/device/bind`). These scripts automate:
- Resolving friendly names to IEEE addresses and correct endpoints
- Skipping Green Power stub endpoints (ep242 on Hue lights)
- Waiting for sleepy dimmers (Lutron Aurora) to wake before firing binds
- Applying named presets that describe your whole room layout

---

## Setup

```bash
./setup.sh                  # creates .venv, installs paho-mqtt + pyyaml
```

**Credentials** — copy `.env.example` to `../.env` (one directory up, alongside
`docker-compose.yml`) and fill in your broker details:

```bash
cp .env.example ../.env
$EDITOR ../.env
```

```ini
MQTT_HOST=192.168.1.76
MQTT_USER=your_username
MQTT_PASSWORD=your_password
```

Any script also accepts `--host`, `--user`, `--password`, and `--base-topic` flags to
override the `.env` values per-run.

---

## Scripts

### `z2mbind.py` — core binding tool

```
usage: z2mbind.py [--json] [--force-db] {list,bind,unbind,unbind-all,preset,audit}
```

**Global flags**

| Flag | Effect |
|---|---|
| `--json` | Machine-readable JSON output on any subcommand |
| `--force-db` | Skip MQTT inventory; read from `../volumes/zigbee/database.db` directly |

#### `list`

```bash
.venv/bin/python z2mbind.py list
.venv/bin/python z2mbind.py list --binds    # only devices with existing binds
```

#### `bind` / `unbind`

```bash
# Per-light bind (sleepy dimmer: rotate/press when prompted)
.venv/bin/python z2mbind.py bind \
    --from "Kitchen Dimmer" \
    --to "Kitchen Ceiling Sink" "Kitchen Ceiling Fridge"

# Group bind (faster: one bind per dimmer, atomic dimming)
.venv/bin/python z2mbind.py bind \
    --from "Kitchen Dimmer" --to "Kitchen" --group

# Verify the bind appeared in bridge/devices after completing
.venv/bin/python z2mbind.py bind \
    --from "Kitchen Dimmer" --to "Kitchen" --group --verify

# Reverse
.venv/bin/python z2mbind.py unbind \
    --from "Kitchen Dimmer" --to "Kitchen Ceiling Sink"
```

Flags: `--clusters` (default: `genOnOff genLevelCtrl`), `--group`, `--dry-run`, `--verify`.

Bind requests **retry once automatically** on timeout (sleepy dimmer may have gone back
to sleep between attempts).

#### `unbind-all`

Remove every bind from a dimmer — useful before re-pairing or reconfiguring.

```bash
.venv/bin/python z2mbind.py unbind-all --from "Kitchen Dimmer"
.venv/bin/python z2mbind.py unbind-all --from "Kitchen Dimmer" --dry-run
.venv/bin/python z2mbind.py unbind-all --from "Kitchen Dimmer" --verify
.venv/bin/python z2mbind.py unbind-all --from "Kitchen Dimmer" \
    --clusters genOnOff   # limit to specific clusters
```

#### `preset`

Run a named preset from `presets.yaml`:

```bash
.venv/bin/python z2mbind.py preset kitchen              # bind using preset defaults
.venv/bin/python z2mbind.py preset kitchen --dry-run    # preview only
.venv/bin/python z2mbind.py preset kitchen --remove     # unbind the preset
.venv/bin/python z2mbind.py preset kitchen --verify     # verify after binding
.venv/bin/python z2mbind.py preset --all                # run every preset

# Override preset values on the fly
.venv/bin/python z2mbind.py preset kitchen --no-group   # per-light instead of group
.venv/bin/python z2mbind.py preset kitchen --group "Kitchen2"
.venv/bin/python z2mbind.py preset kitchen --clusters genLevelCtrl
```

#### `audit`

Compare a preset's desired bind state to what's actually on the dimmer:

```bash
.venv/bin/python z2mbind.py audit kitchen
.venv/bin/python z2mbind.py audit --all
.venv/bin/python z2mbind.py --json audit kitchen
```

Output shows `OK` / `MISSING` per (dimmer → target) pair, with which clusters are
present and which are absent.

---

### `z2m_groups.py` — group membership

Lights must be **members** of a group for a group-bound dimmer to control them.

```bash
.venv/bin/python z2m_groups.py list
.venv/bin/python z2m_groups.py list "Kitchen"

.venv/bin/python z2m_groups.py add "Kitchen" \
    "Kitchen Ceiling Fridge" "Kitchen Ceiling Sink"
.venv/bin/python z2m_groups.py remove "Kitchen" "Kitchen Ceiling Fridge"

# Preset shortcuts
.venv/bin/python z2m_groups.py preset kitchen          # add all preset lights
.venv/bin/python z2m_groups.py preset kitchen --remove
.venv/bin/python z2m_groups.py preset kitchen --dry-run

# Audit: compare preset expected members to actual group members
.venv/bin/python z2m_groups.py audit kitchen
.venv/bin/python z2m_groups.py audit --all
.venv/bin/python z2m_groups.py --json audit kitchen
```

`audit` prints `OK` / `!!` (missing from group) / `??` (in group but not in preset)
per light.

---

### `z2m_devices.py` — device inspection

```bash
.venv/bin/python z2m_devices.py                  # all devices
.venv/bin/python z2m_devices.py kitchen           # substring filter on name
.venv/bin/python z2m_devices.py --dimmers         # sources (have output genOnOff+genLevelCtrl)
.venv/bin/python z2m_devices.py --lights          # targets (have input genOnOff+genLevelCtrl)
.venv/bin/python z2m_devices.py --binds           # only devices with existing binds
.venv/bin/python z2m_devices.py --health          # show ONLINE / OFFLINE per device
.venv/bin/python z2m_devices.py --json            # JSON output
```

Shows IEEE address, manufacturer/model, endpoints with their input/output cluster lists,
and any existing binds. Use this to find friendly names and verify bind state.

---

### `z2m_bind_on_join.py` — bind at pair time

Fires a bind the instant a device joins/announces. Use when pairing a **new or replaced
sleepy dimmer** — catches the brief awake window right after interview, before the
dimmer goes back to sleep.

```bash
# Start listening, then immediately pair the device in the z2m UI
.venv/bin/python z2m_bind_on_join.py \
    --ieee 0xffff000fe7fc9e05 \
    --from "Kitchen Pantry Dimmer" \
    --to "Kitchen" --group
```

---

### `z2m_rejoin.py` — remove and re-pair a device

Removes a device, opens permit join, waits for it to rejoin, renames it, and re-adds
it to groups. Use when **replacing a dead bulb**.

```bash
# Explicit group
.venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle" \
    --rename "Kitchen Ceiling Middle" \
    --groups "Kitchen"

# Auto-resolve group from preset (adds to group if device is in preset lights)
.venv/bin/python z2m_rejoin.py "Kitchen Ceiling Middle" \
    --rename "Kitchen Ceiling Middle" \
    --preset kitchen
```

---

### `_watch.py` — live event tail

```bash
.venv/bin/python _watch.py                       # all events, run forever
.venv/bin/python _watch.py --filter kitchen      # filter by device name
.venv/bin/python _watch.py --actions             # dimmer presses/rotations only
.venv/bin/python _watch.py --events              # join/leave/interview/announce only
.venv/bin/python _watch.py --state               # state changes only (brightness, on/off, …)
.venv/bin/python _watch.py --timeout 60          # stop after 60 s
```

Useful during pairing to confirm a dimmer is transmitting, or to watch for join/leave
events when replacing a device.

---

### `z2m_control.py` — live on/off/dim/color control

Publishes to `<base>/<name>/set`, so the same command drives an individual device **or**
a group friendly-name. Non-light devices (switches, plugs) honor `state` and ignore
brightness/color. Targets are validated against the live inventory first — an unknown
name is skipped (use `--force` to send anyway). Every verb accepts `--transition SEC`.

```bash
.venv/bin/python z2m_control.py on     "Kitchen"                  # device or group
.venv/bin/python z2m_control.py off    "Office Lamp" "Desk Light" # multiple targets
.venv/bin/python z2m_control.py toggle "Kitchen"
.venv/bin/python z2m_control.py dim    "Kitchen" 50               # brightness percent 0-100
.venv/bin/python z2m_control.py dim    "Kitchen" 50 --transition 2
.venv/bin/python z2m_control.py temp   "Kitchen" 350             # color temperature, mireds
.venv/bin/python z2m_control.py color  "Office Lamp" --hex "#ff8800"
.venv/bin/python z2m_control.py color  "Office Lamp" --rgb 255 136 0   # converted to hex client-side
.venv/bin/python z2m_control.py color  "Office Lamp" --xy 0.4 0.4
.venv/bin/python z2m_control.py set    "Kitchen" --raw '{"state":"ON","brightness":200}'
.venv/bin/python z2m_control.py --dry-run on "Kitchen"           # print payload, don't connect
.venv/bin/python z2m_control.py --json on "Kitchen"             # machine-readable result
```

Notes:
- `dim` is percent 0-100, mapped to z2m's native 0-254 internally; setting a non-zero
  brightness turns most bulbs on. For the raw 0-254 scale use `set --raw`.
- `--rgb` is converted to hex in Python before publishing, so only `hex`/`x`/`y` color
  forms are ever sent to z2m.
- `set --raw` is the escape hatch for any attribute z2m supports (`color_temp_startup`,
  `effect`, scenes, etc.).

---

## Presets (`presets.yaml`)

Presets describe your room layout: which dimmers, which lights, and optionally a group.

```yaml
kitchen:
  group: Kitchen          # bind each dimmer to this group (preferred)
  clusters:
    - genLevelCtrl        # cluster(s) to bind
  dimmers:
    - Kitchen Sink Dimmer
    - Kitchen Stove Dimmer
    - Living Room Kitchen Dimmer
  lights:                 # used for per-light mode and group membership audit
    - Kitchen Ceiling Fridge
    - Kitchen Ceiling Backdoor
    - Kitchen Ceiling Stove
    - Kitchen Ceiling Sink
    - Kitchen Ceiling Pantry
    - Kitchen Ceiling Middle
```

**Per-dimmer cluster override** — a dimmer entry can be a dict instead of a string:

```yaml
dimmers:
  - name: Kitchen Sink Dimmer
    clusters: [genOnOff, genLevelCtrl]   # overrides preset-level clusters
  - Kitchen Stove Dimmer                  # uses preset-level clusters
```

When `group` is set, `preset` defaults to group mode (one bind per dimmer). Pass
`--no-group` to force per-light mode.

---

## Key design notes

- **Endpoint auto-selection** — Hue LCD006 lights have ep11 (real light) and ep242
  (Green Power stub). The tool always skips ep242 and picks ep11. Other non-matching
  endpoints are similarly filtered.
- **Idempotent** — re-binding is harmless; z2m silently overwrites.
- **Group bind preferred** — one bind per dimmer instead of N (one per light). Less
  battery load on sleepy dimmers; all lights dim atomically. Requires lights to be
  group members (`z2m_groups.py`).
- **Retry on timeout** — bind requests are retried once if the dimmer doesn't
  acknowledge in time.
- **Inventory source** — reads the retained `zigbee2mqtt2/bridge/devices` message.
  Falls back to `../volumes/zigbee/database.db` if MQTT is unavailable, or when
  `--force-db` is passed.
- **No config mutations** — all changes go through MQTT bridge requests. `database.db`
  and `configuration.yaml` are never written directly.
