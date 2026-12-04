"""Runs the Home Assistant client against a tiny fake HA websocket server."""

import asyncio

from aiohttp import WSMsgType, web

from floorplan_presence.models import Floorplan, Sensor
from floorplan_presence.sources.homeassistant import HomeAssistantClient


async def fake_ha(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    await ws.send_json({"type": "auth_required"})
    auth = await ws.receive_json()
    if auth.get("access_token") != "good":
        await ws.send_json({"type": "auth_invalid"})
        return ws
    await ws.send_json({"type": "auth_ok"})
    async for msg in ws:
        if msg.type != WSMsgType.TEXT:
            break
        m = msg.json()
        if m["type"] == "get_states":
            await ws.send_json({"id": m["id"], "type": "result", "success": True, "result": [
                {"entity_id": "sensor.lounge_radar_target_1_x", "state": "-420"},
                {"entity_id": "sensor.lounge_radar_target_1_y", "state": "2310"},
                {"entity_id": "sensor.lounge_radar_target_2_x", "state": "0"},
                {"entity_id": "sensor.lounge_radar_target_2_y", "state": "0"},
                {"entity_id": "sensor.office_radar_target_1_x", "state": "unavailable"},
            ]})
        elif m["type"] == "subscribe_events":
            await ws.send_json({"id": m["id"], "type": "result", "success": True, "result": None})
            await ws.send_json({"id": m["id"], "type": "event", "event": {"data": {
                "entity_id": "sensor.lounge_radar_target_2_x", "new_state": {"state": "500"}}}})
            await ws.send_json({"id": m["id"], "type": "event", "event": {"data": {
                "entity_id": "sensor.lounge_radar_target_2_y", "new_state": {"state": "1000"}}}})
    return ws


async def test_reads_ld2450_targets():
    app = web.Application()
    app.router.add_get("/api/websocket", fake_ha)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    client = HomeAssistantClient(f"ws://127.0.0.1:{port}/api/websocket", f"http://127.0.0.1:{port}", "good")
    try:
        await client.start()
        for _ in range(50):
            if "sensor.lounge_radar_target_2_y" in client.states and client.states["sensor.lounge_radar_target_2_y"] == "1000":
                break
            await asyncio.sleep(0.05)
        assert client.connected
        assert client.ld2450_devices() == ["lounge_radar", "office_radar"]
        plan = Floorplan(sensors=[Sensor("s", 11.05, 4.4, 180, ha_prefix="lounge_radar", id="s1")])
        targets = client.targets(plan, 0)
        assert [(t.index, t.x_mm, t.y_mm) for t in targets] == [(1, -420, 2310), (2, 500, 1000)]
    finally:
        await client.stop()
        await runner.cleanup()


async def test_bad_token_is_reported():
    app = web.Application()
    app.router.add_get("/api/websocket", fake_ha)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    client = HomeAssistantClient(f"ws://127.0.0.1:{port}/api/websocket", "", "bad")
    try:
        await client.start()
        for _ in range(40):
            if client.last_error:
                break
            await asyncio.sleep(0.05)
        assert not client.connected
        assert "rejected" in client.last_error
    finally:
        await client.stop()
        await runner.cleanup()
