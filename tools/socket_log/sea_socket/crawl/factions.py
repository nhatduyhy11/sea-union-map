"""Fetch and validate the four faction guild-score rosters."""

import asyncio
import json
from functools import partial
from pathlib import Path

from playwright.async_api import Page

from sea_socket.crawl.router import REQUEST_PACE, CrawlRouter, inject_retrying
from sea_socket.data_types import FactionDetail
from sea_socket.faction_scores import (
    FACTION_IDS,
    invalid_faction_detail,
    parse_faction_detail,
)
from sea_socket.protocol import FACTION_DETAIL_CMD, SEA_MODULE


async def fetch_faction_details(page: Page, router: CrawlRouter, out_dir: Path) -> dict[int, FactionDetail]:
    """Retry invalid roster replies and fail before saving incomplete guild scores."""
    details: dict[int, FactionDetail] = {}
    for faction_id in FACTION_IDS:
        node_total = sum(
            state["faction_scores"].get(faction_id, 0)
            for state in router.node_states.values()
        )
        invalid = partial(invalid_faction_detail, faction_id=faction_id, node_total=node_total)
        header, body, retries = await inject_retrying(
            page, router, SEA_MODULE, FACTION_DETAIL_CMD, [(1, faction_id)], invalid)
        if invalid(header, body):
            raise RuntimeError(f"invalid guild scores for faction {faction_id} after {retries} retries")
        detail = parse_faction_detail(body)
        details[faction_id] = detail
        print(f"[faction] {faction_id}: {len(detail['guilds'])} guilds, "
              + f"score={sum(row['score'] for row in detail['guilds'])}, "
              + f"retries={retries}", flush=True)
        await asyncio.sleep(REQUEST_PACE)
    _ = (out_dir / "guild-scores.json").write_text(
        json.dumps(details, ensure_ascii=False, indent=1), encoding="utf-8")
    return details
