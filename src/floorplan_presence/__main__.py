"""Start the app: python -m floorplan_presence"""

from __future__ import annotations

import logging


def main() -> None:
    from nicegui import ui

    from . import config
    from .engine import Engine
    from .ui.app import setup

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = config.load()
    setup(Engine(settings))
    ui.run(
        host="0.0.0.0",
        port=settings.port,
        title="Floorplan Presence",
        reload=False,
        show=False,
        favicon="📍",
        show_welcome_message=not settings.addon,
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
