import json

from floorplan_presence import config


def test_addon_detected_from_options_file(tmp_path, monkeypatch):
    opts = tmp_path / "options.json"
    opts.write_text(json.dumps({"mqtt_host": "core-mosquitto", "mqtt_user": "u"}))
    monkeypatch.setattr(config, "ADDON_OPTIONS", opts)
    s = config.load({"SUPERVISOR_TOKEN": "abc"})
    assert s.addon and s.port == 8099 and s.ha_token == "abc"
    assert s.ha_ws_url == "ws://supervisor/core/websocket"


def test_addon_without_token_in_env_still_uses_ingress_port(tmp_path, monkeypatch):
    opts = tmp_path / "options.json"
    opts.write_text(json.dumps({"mqtt_user": "u"}))
    monkeypatch.setattr(config, "ADDON_OPTIONS", opts)
    s = config.load({})
    assert s.addon and s.port == 8099
