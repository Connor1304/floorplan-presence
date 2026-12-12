# Floorplan Presence

Draw your home's floorplan, place mmWave presence sensors (like the HLK-LD2450) on it,
see people move around live, and draw zones such as "Sofa" or "Desk". Each zone becomes
an occupancy sensor you can use in automations.

![Floorplan Presence with a simulated person in the living room](docs/screenshot.png)

It's one Python app that runs:

- **inside Home Assistant** as an add-on, in the sidebar, or
- **on its own** on a Mac, a server or in Docker, talking to Home Assistant over the network,
- or with **no hardware at all**, using simulated people, which is how you build and test it.

## Quick start on a Mac (simulated people)

```bash
git clone https://github.com/Connor1304/floorplan-presence
cd floorplan-presence
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m floorplan_presence
```

Open <http://localhost:8080>. A sample flat loads with one sensor and a pretend person
walking around. Your plan is saved in `data/floorplan.json`.

## Connect to Home Assistant

1. In Home Assistant, open your profile, then **Security**, and create a **long-lived access token**.
2. Easiest: open **Setup › Home Assistant and MQTT** in the app and paste the address and
   token there. They're saved in `data/settings.json` (readable only by you, never committed).
   Or set them as environment variables before starting:

```bash
export FP_HA_URL=http://homeassistant.local:8123
export FP_HA_TOKEN=paste-your-token-here
export FP_MQTT_HOST=homeassistant.local
export FP_MQTT_USER=your-mqtt-user
export FP_MQTT_PASSWORD=your-mqtt-password
python -m floorplan_presence
```

3. Click your sensor on the plan and pick its **Home Assistant device**. The list shows every
   device that has `sensor.<name>_target_1_x` entities, which is what ESPHome's LD2450
   component creates.
4. Each zone shows up in HA as `binary_sensor.<zone name>_zone` (device "Floorplan Presence"),
   ready for automations.

Don't commit your token. The `.env` file name is already in `.gitignore` if you want to keep
the exports there and `source .env`.

| Setting            | What it is                                  | Default        |
|--------------------|---------------------------------------------|----------------|
| `FP_HA_URL`        | Home Assistant address                      | none (simulator) |
| `FP_HA_TOKEN`      | Long-lived access token                     |                |
| `FP_MQTT_HOST`     | MQTT broker for publishing zones            | none           |
| `FP_MQTT_PORT`     |                                             | 1883           |
| `FP_MQTT_USER` / `FP_MQTT_PASSWORD` | Broker login               |                |
| `FP_SIMULATE`      | `1` to use pretend people even with HA set  | 0              |
| `FP_DATA_DIR`      | Where the floorplan is saved                | `./data`       |
| `FP_PORT`          | Web port                                    | 8080           |

## Run in Docker (e.g. Unraid)

```bash
docker build -t floorplan-presence .
docker run -d -p 8080:8080 -v floorplan-data:/data \
  -e FP_HA_URL=http://homeassistant.local:8123 -e FP_HA_TOKEN=... \
  -e FP_MQTT_HOST=homeassistant.local floorplan-presence
```

## Install as a Home Assistant add-on

The `addon/` folder is a Home Assistant add-on. Home Assistant builds add-ons from
GitHub, so this works once the repository is **public**:
**Settings > Add-ons > Add-on store > ⋮ > Repositories**, add this repo's URL, then install
**Floorplan Presence**. It appears in the sidebar as **Floorplan** and uses the Mosquitto
add-on for zones.

## How it works

| File | What it does |
|------|--------------|
| `models.py` | Rooms, sensors and zones, all in metres. (0, 0) is the plan's top-left corner, y points down. |
| `geometry.py` | Turns a sensor reading (mm, from the sensor's point of view) into a spot on the plan, and back. |
| `calibration.py` | Works out a sensor's position, facing and flip from 3 or 4 spots you stand on. See [docs/calibration.md](docs/calibration.md). |
| `zones.py` | Which zones are occupied, with a hold time so sitting still doesn't switch a zone off. |
| `sources/simulator.py` | Pretend people, one per sensor. |
| `sources/homeassistant.py` | Live LD2450 readings from Home Assistant's websocket API. |
| `mqtt.py` | Publishes each zone as an occupancy sensor using MQTT discovery. |
| `engine.py` | Runs 5 times a second: readings → plan positions → zones → MQTT. |
| `ui/app.py` | The web interface, written in Python with [NiceGUI](https://nicegui.io). |

Run the tests with `pytest`.

## What you can do

- **Now**: who's home and where, each room and zone with how long it's been busy or empty.
- **Zones**: add one from a preset (Sofa, Bed, Desk, Doorway, Armchair) or draw your own.
  Drag corners to reshape, drag the middle to move. Undo is in Setup.
- **Automations**: on a zone, pick a light or switch and say what happens when someone
  arrives and when it's been empty for a while. It's saved straight into Home Assistant.
- **Notifications**: in Setup › Notifications pick your phone (the Home Assistant app's
  `notify.mobile_app_…` service), set quiet hours, then switch on alerts per zone.
- **History**: time in each zone today, a list of comings and goings, and a heatmap of where
  time is spent.
- **Calibration**: stand on a few spots and the app works out where the sensor is.
- Works on a phone: add it to your home screen for a full-screen app.

## Roadmap

- [x] Draw rooms and zones, place and rotate sensors
- [x] Live people from Home Assistant or the simulator
- [x] Zones as Home Assistant occupancy sensors over MQTT
- [x] Calibration maths
- [x] Calibration screen: tap a spot, stand on it, repeat, sensor placed for you
- [x] Drag to move and reshape things on the plan
- [x] "When zone…, do…" automation builder
- [x] Phone notifications through the Home Assistant app
- [x] History and heatmap
- [ ] LD2410C sensors as whole-room presence
- [ ] Push zones to the LD2450's own 3 zones
- [ ] Live updates between several open browsers
