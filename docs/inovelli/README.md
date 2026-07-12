# Inovelli Blue Series (Zigbee) — Configuration Reference

A complete reference for the configuration settings of the two **Inovelli Blue Series
Zigbee** devices on this network, compiled from Inovelli's official Help Center parameter
pages, the product manuals (PDF), and the Zigbee2MQTT device pages.

| Model | Product | Friendly name here | IEEE |
|-------|---------|--------------------|------|
| **VZM31-SN** | Blue Series 2-1 Switch / Dimmer | **Kitchen Sink Switch** | `0x5c3aa2fffe31fa81` |
| **VZM36** | Blue Series Fan/Light Canopy Module | **Guest Bedroom Ceiling** | `0x0c2a6ffffef2a0a5` |

> **How settings are applied here:** z2m doesn't speak in raw "parameter numbers" — it
> exposes each parameter as a named property you publish to
> `zigbee2mqtt2/<Friendly Name>/set`. Every table below gives the **parameter number ↔ z2m
> property name** mapping, and the exact MQTT payloads are in
> [Setting parameters over MQTT](#setting-parameters-over-mqtt).

## Contents

- [Value conventions (read this first)](#value-conventions-read-this-first)
- [VZM31-SN — Blue Series 2-1 Switch / Dimmer](#vzm31-sn--blue-series-2-1-switch--dimmer) — *Kitchen Sink Switch*
  - [Full parameter table](#vzm31-sn-full-parameter-table)
  - [LED bar: color, intensity & the notification LEDs](#led-bar-color-intensity--the-notification-leds)
  - [LED effects & notifications (animations)](#led-effects--notifications-animations)
- [VZM36 — Blue Series Fan/Light Canopy Module](#vzm36--blue-series-fanlight-canopy-module) — *Guest Bedroom Ceiling*
  - [Light endpoint (ep1) parameters](#vzm36-light-endpoint-ep1)
  - [Fan endpoint (ep2) parameters](#vzm36-fan-endpoint-ep2)
  - [Breeze mode](#vzm36-breeze-mode)
- [Setting parameters over MQTT](#setting-parameters-over-mqtt)
- [Smart bulb mode & binding (why it matters in this repo)](#smart-bulb-mode--binding-why-it-matters-in-this-repo)
- [Live config snapshots](#live-config-snapshots)
- [Sources](#sources)

---

## Value conventions (read this first)

These conventions repeat across every parameter on both devices:

- **Speed/ramp params (1–8):** each unit ≈ 100 ms. `0` = instant, `127` = ~12.7 s. On a
  **Local** param, `127` means "sync to the matching Remote param."
- **Level params:** `0–254`/`0–255` maps to ~0–100 %. `255` on a *default level* means
  "restore last state."
- **LED color (0–255):** a hue wheel, `value/255 × 360°` → `0`=red, `85`=green, `170`=blue,
  `255`=**white** (special-cased). Size-3 parameter. z2m also accepts the color **names**
  Red, Orange, Yellow, Green, Cyan, Blue, Violet, Pink, White.
- **LED intensity:** `0–100` %. `0` = that LED off. `101` on a per-LED param = "sync to the
  all-LED default (P97/P98)."
- **Read-only params** (21, 30/31, 32, 33, 51) report state and cannot be written.
- **Parameter bands:** 1–8 dimming/ramp · 9–17 levels/behavior · 18–33 power/wiring/thermal
  · 50–56 buttons/smart-bulb · 60–100 LEDs · 120–134 fan/aux/binding · 256–263 modes/protection.

---

## VZM31-SN — Blue Series 2-1 Switch / Dimmer

The flagship wall switch — works as on/off **or** dimmer, with a 7-segment RGB LED bar.
Ships in **On/Off mode** by default (P258=1); switch to Dimmer via `outputMode`. This is
the **Kitchen Sink Switch** in this repo.

**Endpoints:** ep1 is the load. **ep2 and ep3** exist purely as scene/binding sources
(they carry `genOnOff`/`genLevelCtrl` **out** clusters). When binding to a smart bulb you
bind from **ep2** — see [Smart bulb mode & binding](#smart-bulb-mode--binding-why-it-matters-in-this-repo).

### VZM31-SN full parameter table

| # | Parameter | z2m property | Range | Default | Size | Function |
|---|-----------|--------------|-------|---------|------|----------|
| 1 | Dimming Speed Up (Remote) | `dimmingSpeedUpRemote` | 0–126 | 25 | 1 | Remote dim-up rate. 0=instant, 5=500 ms, 126=12.6 s |
| 2 | Dimming Speed Up (Local) | `dimmingSpeedUpLocal` | 0–127 | 127 | 1 | Local dim-up rate; 127 = sync to P1 |
| 3 | Ramp Rate Off→On (Remote) | `rampRateOffToOnRemote` | 0–127 | 127 | 1 | Remote turn-on ramp; 127 = sync to P1 |
| 4 | Ramp Rate Off→On (Local) | `rampRateOffToOnLocal` | 0–127 | 127 | 1 | Local turn-on ramp; 127 = sync to P3 |
| 5 | Dimming Speed Down (Remote) | `dimmingSpeedDownRemote` | 0–127 | 127 | 1 | Remote dim-down rate; 127 = sync to P1 |
| 6 | Dimming Speed Down (Local) | `dimmingSpeedDownLocal` | 0–127 | 127 | 1 | Local dim-down rate; 127 = sync to P2 |
| 7 | Ramp Rate On→Off (Remote) | `rampRateOnToOffRemote` | 0–127 | 127 | 1 | Remote turn-off ramp; 127 = sync to P3 |
| 8 | Ramp Rate On→Off (Local) | `rampRateOnToOffLocal` | 0–127 | 127 | 1 | Local turn-off ramp; 127 = sync to P4 |
| 9 | Minimum Dim Level | `minimumLevel` | 1–254 | 1 | 1 | Lowest allowed brightness (avoid flicker on LED loads) |
| 10 | Maximum Dim Level | `maximumLevel` | 2–255 | 255 | 1 | Highest allowed brightness |
| 11 | Invert Switch | `invertSwitch` | 0–1 | 0 | 1 | Reverse paddle (0=normal, 1=inverted) |
| 12 | Auto-Off Timer | `autoTimerOff` | 0–32767 | 0 | 2 | Auto-off after N seconds (0=disabled) |
| 13 | Default Level (Local) | `defaultLevelLocal` | 0–255 | 255 | 1 | Level when turned on at the paddle (255=last state) |
| 14 | Default Level (Remote) | `defaultLevelRemote` | 0–255 | 255 | 1 | Level when turned on remotely (255=last state) |
| 15 | Level After Power Restored | `stateAfterPowerRestored` | 0–255 | 255 | 1 | Level after an outage (0=off, 255=last state) |
| 17 | LED Indicator Timeout | `loadLevelIndicatorTimeout` | 0–11 | 11 | 1 | Seconds the level bar shows after a change (0=always off, 11=always on) |
| 18 | Active Power Reports | `activePowerReports` | 0–32767 | 10 | 2 | Report on power change ≥ this (units of 0.1 W) |
| 19 | Periodic Power/Energy Reports | `periodicPowerAndEnergyReports` | 0–32767 | 3600 | 2 | Report interval in seconds (0=disabled) |
| 20 | Active Energy Reports | `activeEnergyReports` | 0–32767 | 10 | 2 | Report on energy change ≥ this (units of 0.01 kWh) |
| 21 | AC Power Type *(read-only)* | `powerType` | 0–1 | 1 | 1 | Detected wiring: 0=non-neutral, 1=neutral |
| 22 | Switch Type | `switchType` | 0–3 | 0 | 1 | 0=Single-Pole, 1=3-Way Dumb, 2=3-Way Aux, 3=Single-Pole Full Sine |
| 25 | Non-Neutral Output | `higherOutputInNonNeutral` | 0–1 | 1 | 1 | Non-neutral output level (0=throttled, 1=full) |
| 26 | Leading/Trailing Edge | `dimmingMode` | 0–1 | 0 | 1 | 0=leading edge, 1=trailing edge (**neutral wiring only**) |
| 32 | Internal Temperature *(read-only)* | `internalTemperature` | 0–127 | — | 1 | Chip temperature (°C) |
| 33 | Overheat Protection *(read-only)* | `overheat` | 0–1 | 0 | 1 | Trips off at 90 °C, resets at 70 °C |
| 50 | Button Press Delay | `buttonDelay` | 0–9 | 5 | 1 | Delay before action, to allow multi-taps (0=instant … 9=900 ms) |
| 51 | Device Bind Number *(read-only)* | `deviceBindNumber` | 0–255 | 0 | 1 | Count of Zigbee bindings on the switch |
| 52 | Smart Bulb Mode | `smartBulbMode` | 0–1 | 0 | 1 | Keeps load at full power, sends digital on/off/level instead of cutting mains |
| 53 | 2× Tap Up → Max | `doubleTapUpToParam55` | 0–1 | 0 | 1 | Enable double-tap-up to a set level |
| 54 | 2× Tap Down → Min | `doubleTapDownToParam56` | 0–1 | 0 | 1 | Enable double-tap-down to a set level |
| 55 | 2× Tap Up Level | `brightnessLevelForDoubleTapUp` | 2–254 | 254 | 1 | Target level for double-tap-up |
| 56 | 2× Tap Down Level | `brightnessLevelForDoubleTapDown` | 0–254 | 2 | 1 | Target level for double-tap-down (0=off) |
| 60 | LED 1 Color When On | `defaultLed1ColorWhenOn` | 0–255 | 255 | 3 | Bottom LED color, load on (255=sync to P95) |
| 61 | LED 1 Color When Off | `defaultLed1ColorWhenOff` | 0–255 | 255 | 3 | Bottom LED color, load off (255=sync to P96) |
| 62 | LED 1 Intensity When On | `defaultLed1IntensityWhenOn` | 0–101 | 101 | 1 | Bottom LED brightness on (101=sync to P97) |
| 63 | LED 1 Intensity When Off | `defaultLed1IntensityWhenOff` | 0–101 | 101 | 1 | Bottom LED brightness off (101=sync to P98) |
| 65–68 | LED 2 Color/Intensity On/Off | `defaultLed2ColorWhenOn/Off`, `defaultLed2IntensityWhenOn/Off` | as LED 1 | 255/101 | 3/1 | Second LED |
| 70–73 | LED 3 Color/Intensity On/Off | `defaultLed3…` | as LED 1 | 255/101 | 3/1 | Third LED |
| 75–78 | LED 4 Color/Intensity On/Off | `defaultLed4…` | as LED 1 | 255/101 | 3/1 | Middle LED |
| 80–83 | LED 5 Color/Intensity On/Off | `defaultLed5…` | as LED 1 | 255/101 | 3/1 | Fifth LED |
| 85–88 | LED 6 Color/Intensity On/Off | `defaultLed6…` | as LED 1 | 255/101 | 3/1 | Sixth LED |
| 90–93 | LED 7 Color/Intensity On/Off | `defaultLed7…` | as LED 1 | 255/101 | 3/1 | Top LED |
| 95 | Default LED Color — On | `ledColorWhenOn` | 0–255 | 170 | 3 | All-LEDs color when load is on (170=blue) |
| 96 | Default LED Color — Off | `ledColorWhenOff` | 0–255 | 170 | 3 | All-LEDs color when load is off |
| 97 | Default LED Intensity — On | `ledIntensityWhenOn` | 0–100 | 33 | 1 | All-LEDs brightness when on |
| 98 | Default LED Intensity — Off | `ledIntensityWhenOff` | 0–100 | 1 | 1 | All-LEDs brightness when off |
| 100 | LED Bar Scaling | `ledBarScaling` | 0–1 | 0 | 1 | 0=Gen3 (VZM) scaling, 1=Gen2 compatibility |
| 120 | Single-Tap Behavior | `singleTapBehavior` | 0–2 | 0 | 1 | How a single tap sets level (old/new behavior) |
| 121 | Fan Timer Mode | `fanLedLevelType`* | 0–1 | 0 | 1 | Fan countdown timer display |
| 123 | Aux Switch Unique Scenes | `auxSwitchUniqueScenes` | 0–1 | 0 | 1 | Aux paddle fires its own scenes vs mirroring the main |
| 125 | Binding Off→On Sync Level | `bindingOffToOnSyncLevel` | 0–1 | 0 | 1 | Bound devices turn on to P13/P14 default level |
| 130 | Fan Control Mode | `fanControlMode` | 0–2 | 0 | 1 | Disabled / Multi-Tap / Cycle / Toggle for controlling a fan |
| 131 | Low Level (Fan Mode) | `lowLevelForFanControlMode` | 2–254 | 63 | 1 | Fan "low" level |
| 132 | Medium Level (Fan Mode) | `mediumLevelForFanControlMode` | 2–254 | 128 | 1 | Fan "medium" level |
| 133 | High Level (Fan Mode) | `highLevelForFanControlMode` | 2–254 | 254 | 1 | Fan "high" level |
| 134 | LED Color (Fan Mode) | `ledColorForFanControlMode` | 0–255 | 212 | 1 | LED bar color while in fan-control mode |
| 256 | Local Protection | `localProtection` | 0–1 | 0 | 1 | 1 = disable paddle control |
| 257 | Remote Protection | `remoteProtection` | 0–1 | 0 | 1 | 1 = disable app/remote control |
| 258 | Switch Mode (Output) | `outputMode` | 0–1 | 1 | 1 | 0=Dimmer, 1=On/Off |
| 259 | One LED Mode | `onOffLedMode` | 0–1 | 0 | 1 | 0=full 7-LED bar, 1=single LED (Gen2 look) |
| 260 | Firmware Update Indicator | `firmwareUpdateInProgressIndicator` | 0–1 | 1 | 1 | LED animation during OTA |
| 261 | Relay Click | `relayClick` | 0–1 | 0 | 1 | 0=relay click audible, 1=silent (dimmer/smart-bulb mode) |
| 262 | Clear Notification via 2× Config Tap | `doubleTapClearNotifications` | 0–1 | 0 | 1 | Double-tap config button clears an active notification |
| 263 | Fan LED Bar Level Type | `fanLedLevelType` | 0–10 | 0 | 1 | LED bar display mode (dimmer vs 3-speed) when used for a fan |

*The `fanLedLevelType` property in z2m corresponds to the fan LED bar display; the "Fan
Timer Mode" concept (P121) may not be separately exposed on all firmwares.*

### LED bar: color, intensity & the notification LEDs

The LED bar is **7 addressable RGB segments**. Two layers of control:

1. **Defaults for the whole bar** (P95–98): one color + intensity for when the load is
   **on**, another for when it's **off**. This is the everyday look.
2. **Per-LED overrides** (P60–93): each LED (1 = bottom … 7 = top) has its own color/intensity
   for on and off. A per-LED value of `255` (color) or `101` (intensity) means "fall back to
   the P95–P98 default."

**Color scale (0–255)** — a hue wheel:

| Value | Color | Value | Color |
|-------|-------|-------|-------|
| 0 | Red | 128 | Cyan |
| 21 | Orange | 170 | Blue |
| 42 | Yellow | 191 | Violet |
| 85 | Green | 212 | Pink |
| — | — | 255 | **White** (special-cased) |

### LED effects & notifications (animations)

Beyond static colors, the switch can play **temporary animations** on the whole bar or a
single LED — used for notifications (doorbell, laundry done, alarm, etc.). Sent as one-shot
commands, not stored parameters.

**Whole-bar effect** — publish to `zigbee2mqtt2/Kitchen Sink Switch/set`:

```json
{ "led_effect": { "effect": "pulse", "color": 170, "level": 100, "duration": 60 } }
```

Effects: `off`, `solid`, `fast_blink`, `slow_blink`, `medium_blink`, `pulse`, `chase`,
`slow_chase`, `fast_chase`, `open_close`, `small_to_big`, `aurora`, `slow_falling`,
`medium_falling`, `fast_falling`, `slow_rising`, `medium_rising`, `fast_rising`,
`slow_siren`, `fast_siren`, `clear_effect`.

**Single-LED effect:**

```json
{ "individual_led_effect": { "led": 3, "effect": "blink", "color": 0, "level": 100, "duration": 255 } }
```

- `led`: `1`–`7` (bottom → top).
- Effects: `off`, `solid`, `fast_blink`, `slow_blink`, `pulse`, `chase`, `falling`,
  `rising`, `aurora`, `clear_effect`.

**Shared scales:** `color` 0–255 (hue wheel; 255=white) · `level` 0–100 % · `duration`
`1–60`=seconds, `61–120`=minutes (val−60), `121–254`=hours (val−120), `255`=indefinite.

> Preview effects with the **[Inovelli Switch Toolbox](https://inovelliusa.github.io/inovelli-switch-toolbox/)** — select VZM31-SN.

---

## VZM36 — Blue Series Fan/Light Canopy Module

An **in-canopy module** (not a wall switch — no paddle, no LED bar) providing **both** a
dimmable **light** output (ep1) and a **fan-speed** output (ep2). Usually paired with a
wall switch. In this repo it's the **Guest Bedroom Ceiling**.

**Endpoint naming in z2m:** the two endpoints appear as sub-devices `l1` (light) and `l2`
(fan), and every parameter carries a **`_1` (light) or `_2` (fan) suffix** in its property
name — e.g. `minimumLevel_1` (light) vs `minimumLevel_2` (fan). The main topic reports both.

### VZM36 light endpoint (ep1)

| # | Parameter | z2m property | Range | Default | Size | Function |
|---|-----------|--------------|-------|---------|------|----------|
| — | Light State | `state` | ON/OFF/TOGGLE | — | — | Light on/off |
| — | Brightness | `brightness` | 0–254 | — | — | Light level |
| 1 | Dimming Speed Up (Remote) | `dimmingSpeedUpRemote_1` | 0–126 | 25 | 1 | Dim-up rate |
| 3 | Ramp Rate Off→On (Remote) | `rampRateOffToOnRemote_1` | 0–127 | 127 | 1 | Turn-on ramp |
| 5 | Dimming Speed Down (Remote) | `dimmingSpeedDownRemote_1` | 0–127 | 127 | 1 | Dim-down rate |
| 7 | Ramp Rate On→Off (Remote) | `rampRateOnToOffRemote_1` | 0–127 | 127 | 1 | Turn-off ramp |
| 9 | Minimum Dim Level | `minimumLevel_1` | 1–254 | 1 | 1 | Lowest brightness (fix flicker) |
| 10 | Maximum Dim Level | `maximumLevel_1` | 2–255 | 255 | 1 | Highest brightness |
| 12 | Auto-Off Timer | `autoTimerOff_1` | 0–32767 | 0 | 2 | Light off after N seconds |
| 14 | Default Level (Remote) | `defaultLevelRemote_1` | 0–255 | 255 | 1 | Level when turned on remotely (255=last) |
| 15 | Level After Power Restored | `stateAfterPowerRestored_1` | 0–255 | 255 | 1 | Light state after an outage |
| 21 | AC Power Type *(read-only)* | `powerType`* | 0–1 | 1 | 1 | Neutral (1) / non-neutral (0) |
| 25 | Non-Neutral Output | `higherOutputInNonNeutral_1` | 0–1 | 0 | 1 | Full vs throttled output (non-neutral) |
| 26 | Leading/Trailing Edge | `dimmingMode_1` | 0–1 | 0 | 1 | 0=leading, 1=trailing edge |
| 32 | Internal Temperature *(read-only)* | `internalTemperature`* | 0–127 | — | 1 | Chip temperature |
| 33 | Overheat Protection *(read-only)* | `overheat`* | 0–1 | 0 | 1 | Trips at 90 °C, resets at 70 °C |
| 34 | Quick Start Light (time) | `quickStartTime_1` | 0–60 | 0 | 1 | Brief full-power kick when a bulb needs it to start |
| 35 | Quick Start Light Level | `quickStartLevel_1` | 1–254 | 254 | 1 | Level of the quick-start kick |
| 52 | Smart Bulb Mode | `smartBulbMode_1` | 0–1 | 1 | 1 | Keep power on, digital control only |
| 95 | Default LED Color | `ledColorWhenOn_1` | 0–255 | 170 | 3 | Config/indicator LED color (170=blue) |
| 97 | Default LED Intensity | `ledIntensityWhenOn_1` | 0–100 | 20 | 1 | Config/indicator LED brightness |
| 257 | Remote Protection | `remoteProtection`* | 0–1 | 0 | 1 | Lock remote/app control |
| 258 | Switch Mode (Output) | `outputMode_1` | 0–1 | 1 | 1 | Dimmer ↔ On/Off for the light |

### VZM36 fan endpoint (ep2)

| # | Parameter | z2m property | Range | Default | Size | Function |
|---|-----------|--------------|-------|---------|------|----------|
| — | Fan State | `fan_state` | ON/OFF | — | — | Fan on/off |
| — | Fan Mode | `fan_mode` | off, low, smart, medium, high, on | — | — | Fan speed preset |
| 1 | Fan Speed Up (Remote) | `dimmingSpeedUpRemote_2` | 0–126 | 25 | 1 | Speed-up rate |
| 3 | Ramp Rate Off→On (Remote) | `rampRateOffToOnRemote_2` | 0–127 | 127 | 1 | Turn-on ramp |
| 5 | Fan Speed Down (Remote) | `dimmingSpeedDownRemote_2` | 0–127 | 127 | 1 | Speed-down rate |
| 7 | Ramp Rate On→Off (Remote) | `rampRateOnToOffRemote_2` | 0–127 | 127 | 1 | Turn-off ramp |
| 9 | Minimum Fan Speed | `minimumLevel_2` | 1–254 | 1 | 1 | Lowest speed |
| 10 | Maximum Fan Speed | `maximumLevel_2` | 2–255 | 255 | 1 | Highest speed |
| 12 | Auto-Off Timer | `autoTimerOff_2` | 0–32767 | 0 | 2 | Fan off after N seconds |
| 14 | Default Speed (Remote) | `defaultLevelRemote_2` | 0–255 | 255 | 1 | Speed when turned on remotely (255=last) |
| 15 | Speed After Power Restored | `stateAfterPowerRestored_2` | 0–255 | 255 | 1 | Fan speed after an outage |
| 23 | Quick Start Fan | `quickStartTime_2` | 0–10 | 0 | 1 | Full-power kick to start the motor |
| 52 | Smart Fan Mode | `smartBulbMode_2` | 0–1 | 0 | 1 | Keep power on, digital control only |
| 258 | Switch Mode (Output) | `outputMode_2` | 0–1 | 0 | 1 | Ceiling Fan (3-Speed) ↔ Exhaust Fan (On/Off) |

### VZM36 breeze mode

`breezeMode` is a composite that simulates a natural breeze by cycling the fan through up
to 5 speed/time steps:

```json
{ "breezeMode": { "speed1": "low", "time1": 10, "speed2": "medium", "time2": 5,
                  "speed3": "high", "time3": 3, "speed4": "low", "time4": 8,
                  "speed5": "medium", "time5": 6 } }
```

- `speedN`: `low` / `medium` / `high`
- `timeN`: `1`–`80` seconds at that speed

### VZM36 universal / global

| # | Parameter | z2m property | Range | Default | Function |
|---|-----------|--------------|-------|---------|----------|
| 125 | Binding Default Level | `bindingOffToOnSyncLevel`* | 0–1 | 0 | Match default level for Zigbee bindings |
| 260 | Firmware Update Indicator | `firmwareUpdateInProgressIndicator`* | 0–1 | 1 | LED animation during OTA |
| — | Transition | `transition` | 0+ s | 0 | Per-command fade time |
| — | Identify timeout | `identify_timeout` | 1–30 s | 3 | Blink-to-identify duration |

*Properties marked `*` are single-endpoint / global on the VZM36 and do not carry a `_1`/`_2`
suffix (or vary by firmware). Confirm the exact name against the
[VZM36 z2m page](https://www.zigbee2mqtt.io/devices/VZM36.html) for your firmware.*

---

## Setting parameters over MQTT

All settings are applied by writing the **z2m property name** (the column above) to the
device's `/set` topic. The base topic in this repo is `zigbee2mqtt2`.

```bash
# VZM31-SN: make it a dimmer, cap min level, blue bar at 20% when off
mosquitto_pub -h 192.168.1.76 -u "$MQTT_USER" -P "$MQTT_PASSWORD" \
  -t 'zigbee2mqtt2/Kitchen Sink Switch/set' \
  -m '{"outputMode":"Dimmer","minimumLevel":10,"ledColorWhenOff":170,"ledIntensityWhenOff":20}'

# VZM36: raise the light's minimum level and set the fan to 3-speed ceiling mode
mosquitto_pub -h 192.168.1.76 -u "$MQTT_USER" -P "$MQTT_PASSWORD" \
  -t 'zigbee2mqtt2/Guest Bedroom Ceiling/set' \
  -m '{"minimumLevel_1":55,"outputMode_2":"Ceiling Fan (3-Speed)"}'

# Read back any property
mosquitto_pub -h 192.168.1.76 -u "$MQTT_USER" -P "$MQTT_PASSWORD" \
  -t 'zigbee2mqtt2/Kitchen Sink Switch/get' -m '{"smartBulbMode":""}'
```

The retained state topic `zigbee2mqtt2/<Friendly Name>` holds the full current config as
JSON — that's how the [live snapshots below](#live-config-snapshots) were captured.

> **Repo note:** the config scripts read `../.env` for broker creds, but in this checkout
> the `.env` lives **in the repo directory**, so pass creds explicitly (or use
> `--host/--user/--password`). See repo memory *env-file-location*.

---

## Smart bulb mode & binding (why it matters in this repo)

When an Inovelli device controls **smart bulbs** (e.g. Hue) you don't want it cutting mains
power — that kills the bulb's radio. The pattern:

1. **Smart Bulb Mode on** (VZM31 P52 = `Smart Bulb Mode`, VZM36 `smartBulbMode_1`) — the
   device keeps the load energized and sends digital on/off/level commands, so dimming
   doesn't drop power.
2. **Bind from ep2** — the VZM31 exposes `genOnOff`/`genLevelCtrl` **out** clusters on
   **ep2** (and ep3). Smart-bulb binding is done from **ep2**, not ep1. See repo memory
   *inovelli-smart-bulb-recipe* and *z2mbind-no-source-endpoint*.

`bindingOffToOnSyncLevel` (P125) + default levels (P13/P14) set what level bound bulbs jump
to when turned on from off.

---

## Live config snapshots

Pulled live from the retained MQTT state on **2026-07-12**.

### Kitchen Sink Switch — VZM31-SN (firmware 3.04, up to date)

| Setting | Value | Notes |
|---------|-------|-------|
| `state` / `brightness` | ON / 107 | ~42 % |
| `outputMode` | **Dimmer** | P258 |
| `smartBulbMode` | **Smart Bulb Mode** (on) | P52 — matches the Hue recipe |
| `switchType` / `powerType` | Single Pole / Neutral | P22 / P21 |
| `dimmingMode` | Leading edge | P26 |
| `minimumLevel` / `maximumLevel` | 1 / 255 | P9 / P10 — full range |
| `defaultLevelLocal` / `Remote` | 254 / 255 | P13 / P14 |
| `stateAfterPowerRestored` | 255 (last state) | P15 |
| `dimmingSpeedUpRemote` / `Local` | 25 / 30 | P1 / P2 |
| `dimmingSpeedDownRemote` / `Local` | 127 / 30 | P5 / P6 |
| all `rampRate*` | 127 | P3/4/7/8 |
| `buttonDelay` | 300 ms | P50=3 |
| `ledColorWhenOn` / `Off` | 0 / 0 (red) | P95 / P96 |
| `ledIntensityWhenOn` / `Off` | 100 / 0 | P97 / P98 — bright on, dark idle |
| all `defaultLedN…` | 255 / 101 | per-LED overrides all "sync to default" |
| `localProtection` / `remoteProtection` | Disabled / Disabled | P256 / P257 |
| `relayClick` | Disabled (click on) | P261 |
| `power` / `energy` | 7.5 W / 0 kWh | live metering |
| `internalTemperature` / `overheat` | 38 °C / No Alert | P32 / P33 |

**Read:** a smart-bulb dimmer — Smart Bulb Mode on so it never cuts the load, Dimmer output
on a neutral single-pole circuit, red LED bar bright when on and dark when idle. Otherwise
near stock.

### Guest Bedroom Ceiling — VZM36 (firmware 1.02, up to date)

| Setting | Value | Notes |
|---------|-------|-------|
| Light `state` / `brightness` | OFF / 254 | light currently off, was at 100 % |
| `outputMode_1` | Dimmer | light runs as a dimmer |
| `smartBulbMode_1` | Disabled | drives the load directly |
| `minimumLevel_1` / `maximumLevel_1` | **55** / 255 | min raised to stop low-end flicker |
| `dimmingMode_1` | Leading edge | P26 |
| `defaultLevelRemote_1` / `stateAfterPowerRestored_1` | 255 / 255 | restore last |
| `ledColorWhenOn_1` / `ledIntensityWhenOn_1` | 170 (blue) / 1 | config LED dim blue |
| `higherOutputInNonNeutral_1` | Disabled (default) | P25 |
| `quickStartTime_1` / `quickStartLevel_1` | 0 / 254 | quick-start off |
| Fan `fan_state` / `fan_mode` | ON / low | fan running on low |
| `outputMode_2` | Ceiling Fan (3-Speed) | 3-speed ceiling-fan mode |
| `smartBulbMode_2` | Disabled | drives motor directly |
| `minimumLevel_2` / `maximumLevel_2` | 1 / 255 | full range |
| `defaultLevelRemote_2` / `stateAfterPowerRestored_2` | 255 / 255 | restore last |
| `quickStartTime_2` | 0 | motor quick-start off |
| `breezeMode` | None | not configured |

**Read:** a fan/light canopy driving a real ceiling fan + dimmable light directly (no smart
bulb mode). The light's minimum level is raised to 55 to avoid flicker at the low end; the
fan is in 3-speed ceiling mode, currently on low. Mostly stock otherwise.

**Re-capture either snapshot:**

```bash
set -a; . ./.env; set +a
mosquitto_sub -h "$MQTT_HOST" -u "$MQTT_USER" -P "$MQTT_PASSWORD" \
  -t 'zigbee2mqtt2/Kitchen Sink Switch' -C 1        # or 'Guest Bedroom Ceiling'
```

---

## Sources

- Inovelli Help Center — [Blue Series Dimmer Switch • Parameters (VZM31-SN)](https://help.inovelli.com/en/articles/8189241-blue-series-dimmer-switch-parameters)
- Inovelli Help Center — [Blue Series Dimmer Switch • Manual](https://help.inovelli.com/en/articles/8266282-blue-series-dimmer-switch-manual)
- Inovelli Help Center — [Blue Series Fan/Light Canopy Module • Parameters (VZM36)](https://help.inovelli.com/en/articles/8551325-blue-series-fan-light-canopy-module-parameters)
- Inovelli Help Center — [Blue Series Fan/Light Canopy Module • Manual](https://help.inovelli.com/en/articles/8553458-blue-series-fan-light-canopy-module-manual)
- PDF — [Inovelli Blue Series Smart 2-1 Switch Manual (VZM31-SN)](https://community.inovelli.com/uploads/short-url/p6gEbokHBU40uK2I7WLSgectUTz.pdf)
- Zigbee2MQTT device pages — [VZM31-SN](https://www.zigbee2mqtt.io/devices/VZM31-SN.html) · [VZM36](https://www.zigbee2mqtt.io/devices/VZM36.html)
- [Inovelli Firmware (GitHub) — Blue Series / Zigbee](https://github.com/InovelliUSA/Firmware/tree/main/Blue-Series/Zigbee)
- [Inovelli Switch Toolbox — LED effect previewer](https://inovelliusa.github.io/inovelli-switch-toolbox/)

*Compiled 2026-07-12. Defaults and ranges vary slightly by firmware — cross-check against your device's firmware changelog.*
