"""Settings, from environment variables or (as a Home Assistant add-on) /data/options.json.

| Variable          | What                                          | Default            |
|-------------------|-----------------------------------------------|--------------------|
| FP_HA_URL         | Home Assistant address, e.g. http://192.168.1.210:8123 | (none: simulator) |
| FP_HA_TOKEN       | Long-lived access token                       |                    |
| FP_MQTT_HOST      | MQTT broker, e.g. 192.168.1.210               | (none: no MQTT)    |
| FP_MQTT_PORT      |                                               | 1883               |
| FP_MQTT_USER      |                                               |                    |
| FP_MQTT_PASSWORD  |                                               |                    |
| FP_SIMULATE       | 1 = use pretend people even if HA is set      | 0                  |
| FP_DATA_DIR       | Where the floorplan is saved                  | ./data             |
| FP_PORT           | Web port                                      | 8080               |
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

ADDON_OPTIONS = Path("/data/options.json")


@dataclass
class Settings:
    ha_ws_url: str = ""
    ha_rest_url: str = ""
    ha_token: str = ""
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_user: str = ""
    mqtt_password: str = ""
    simulate: bool = False
    data_dir: Path = Path("data")
    port: int = 8080
    addon: bool = False

    @property
    def use_ha(self) -> bool:
        return bool(self.ha_ws_url and self.ha_token) and not self.simulate


def _ws_from_http(url: str) -> str:
    url = url.rstrip("/")
    return url.replace("https://", "wss://", 1).replace("http://", "ws://", 1) + "/api/websocket"


def load() -> Settings:
    env = os.environ
    s = Settings(
        mqtt_host=env.get("FP_MQTT_HOST", ""),
        mqtt_port=int(env.get("FP_MQTT_PORT", "1883")),
        mqtt_user=env.get("FP_MQTT_USER", ""),
        mqtt_password=env.get("FP_MQTT_PASSWORD", ""),
        simulate=env.get("FP_SIMULATE", "0") in ("1", "true", "yes"),
        data_dir=Path(env.get("FP_DATA_DIR", "data")),
        port=int(env.get("FP_PORT", "8080")),
    )
    if url := env.get("FP_HA_URL"):
        s.ha_rest_url = url.rstrip("/")
        s.ha_ws_url = _ws_from_http(url)
        s.ha_token = env.get("FP_HA_TOKEN", "")

    # Running as a Home Assistant add-on: talk to HA through the Supervisor.
    if ADDON_OPTIONS.exists() and env.get("SUPERVISOR_TOKEN"):
        opts = json.loads(ADDON_OPTIONS.read_text())
        s.addon = True
        s.ha_rest_url = "http://supervisor/core"
        s.ha_ws_url = "ws://supervisor/core/websocket"
        s.ha_token = env["SUPERVISOR_TOKEN"]
        s.data_dir = Path("/data")
        s.port = 8099
        s.simulate = bool(opts.get("simulate", False))
        s.mqtt_host = opts.get("mqtt_host", "core-mosquitto")
        s.mqtt_port = int(opts.get("mqtt_port", 1883))
        s.mqtt_user = opts.get("mqtt_user", "")
        s.mqtt_password = opts.get("mqtt_password", "")
    _apply_saved(s)
    return s


def _apply_saved(s: Settings) -> None:
    """Connection details entered in the app's Setup screen win over environment variables."""
    path = s.data_dir / "settings.json"
    if s.addon or not path.exists():
        return
    try:
        saved = json.loads(path.read_text())
    except ValueError:
        return
    if url := saved.get("ha_url"):
        s.ha_rest_url = url.rstrip("/")
        s.ha_ws_url = _ws_from_http(url)
        s.ha_token = saved.get("ha_token", "")
    for key in ("mqtt_host", "mqtt_user", "mqtt_password"):
        if key in saved:
            setattr(s, key, saved[key])
    if "mqtt_port" in saved:
        s.mqtt_port = int(saved["mqtt_port"])


def save_connection(s: Settings, ha_url: str, ha_token: str, mqtt_host: str, mqtt_port: int, mqtt_user: str, mqtt_password: str) -> None:
    """Saves connection details from the Setup screen (kept in the data folder, never in git)."""
    s.ha_rest_url = ha_url.rstrip("/")
    s.ha_ws_url = _ws_from_http(ha_url) if ha_url else ""
    s.ha_token = ha_token
    s.mqtt_host, s.mqtt_port, s.mqtt_user, s.mqtt_password = mqtt_host, int(mqtt_port or 1883), mqtt_user, mqtt_password
    s.data_dir.mkdir(parents=True, exist_ok=True)
    path = s.data_dir / "settings.json"
    path.write_text(json.dumps({
        "ha_url": ha_url, "ha_token": ha_token, "mqtt_host": mqtt_host,
        "mqtt_port": s.mqtt_port, "mqtt_user": mqtt_user, "mqtt_password": mqtt_password,
    }, indent=2))
    path.chmod(0o600)
