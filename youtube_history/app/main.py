"""Add-on entry point: ingress server + poller loop."""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from .browser import BrowserManager
from .config import load_config
from .poller import Poller
from .server import build_app
from .store import Store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("youtube_history")


async def amain() -> None:
    cfg = load_config()
    store = Store(cfg.db_file, cfg.snapshots_dir, cfg.timezone)
    browser = BrowserManager(cfg.profile_dir, cfg.cookies_file)
    poller = Poller(cfg, store, browser)
    app = build_app(cfg, store, browser, poller)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, cfg.listen_host, cfg.listen_port)
    await site.start()
    log.info(
        "YouTube History add-on listening on %s:%d (poll every %d min, depth %d)",
        cfg.listen_host, cfg.listen_port, cfg.poll_minutes, cfg.history_depth,
    )
    poll_task = asyncio.create_task(poller.run_forever())
    try:
        await poll_task
    finally:
        poll_task.cancel()
        await runner.cleanup()


def main() -> None:
    asyncio.run(amain())


if __name__ == "__main__":
    main()
