"""Crawl phases, in run order: entry -> snapshot -> nodes -> boards -> guilds -> briefs.

run_boss_crawl() stops after the node states (entry -> snapshot -> states).

Each phase injects through CrawlRouter and writes its own output file under
out_dir; run_crawl() chains them after an entry (payload_entry, or the GUI
stages in walkthrough.py) has made the server push the 0x72/0x000c snapshot.
"""

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from typing import NoReturn, cast

from browser.auth import NO_GUILD_EXIT, TOKEN_EXPIRED_EXIT
from playwright.async_api import Page

from sea_socket import event_cache, protocol
from sea_socket.crawl import board_codec
from sea_socket.crawl import briefs as crawl_briefs
from sea_socket.crawl.briefs import fetch_player_briefs
from sea_socket.crawl.factions import fetch_faction_details
from sea_socket.crawl.router import (
    REQUEST_PACE,
    CrawlRouter,
    board_throttled,
    inject_retrying,
    state_throttled,
)
from sea_socket.data_types import (
    Board,
    Brief,
    CacheInfo,
    FactionDetail,
    MapSnapshot,
    NodeState,
)
from sea_socket.event_cache import ROOT as CACHE_ROOT
from sea_socket.protocol import (
    BATTLEFIELD_CMD,
    NODE_STATE_CMD,
    RANK_CMD,
    RANK_FACTION,
    RANK_MODULE,
    RANK_NODE,
    RANK_PLAYER,
    SEA_MODULE,
    STANDINGS_CMD,
)

parse_map_snapshot = cast(Callable[[bytes], MapSnapshot], protocol.parse_map_snapshot)
parse_node_state = cast(Callable[[bytes, int], NodeState], protocol.parse_node_state)
parse_standings = cast(Callable[[bytes], list[dict[str, object]]], protocol.parse_standings)
decode_boards = cast(
    Callable[[Page, dict[tuple[int, int], tuple[bytes, bool]]], Awaitable[dict[tuple[int, int], Board]]],
    board_codec.decode_boards)
fetch_guild_briefs = cast(
    Callable[[Page, CrawlRouter, list[int]], Awaitable[dict[str, object]]],
    crawl_briefs.fetch_guild_briefs)
player_ids_from_boards = cast(
    Callable[..., set[str]], crawl_briefs.player_ids_from_boards)
load_info = cast(Callable[[str, str, Path], CacheInfo | None], event_cache.load_info)
info_from_run = cast(Callable[[Path, str, str], CacheInfo], event_cache.info_from_run)
save_info = cast(Callable[[CacheInfo, Path], None], event_cache.save_info)
supplement_briefs = cast(
    Callable[[CacheInfo, list[Brief]], CacheInfo], event_cache.supplement_briefs)

SNAPSHOT_TIMEOUT = 20.0


def write_json(path: Path, data: object) -> None:
    _ = path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


async def fail_with_screenshot(page: Page, out_dir: Path, name: str, message: str) -> NoReturn:
    """Save screens/FAIL-<name>.png (same place as walkthrough stage failures) and raise."""
    fail = out_dir / "screens" / f"FAIL-{name}.png"
    _ = await page.screenshot(path=str(fail))
    raise RuntimeError(f"{message}; evidence: {fail}")


async def wait_login(page: Page, router: CrawlRouter, out_dir: Path,
                     login_timeout: float) -> None:
    """Await the boot login signal before account checks or game requests."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + login_timeout
    while router.login_done_ms is None and loop.time() < deadline:
        if router.token_expired:
            print("[auth] token expired: SDK auto-login returned 401", flush=True)
            raise SystemExit(TOKEN_EXPIRED_EXIT)
        if router.no_guild:
            print("[guild] character is not in a guild: sea data unavailable", flush=True)
            raise SystemExit(NO_GUILD_EXIT)
        await asyncio.sleep(0.2)
    if router.login_done_ms is None:
        await fail_with_screenshot(page, out_dir, "no-login",
                                   f"no 0x72/0x0002 within {login_timeout}s")


async def payload_entry(page: Page, router: CrawlRouter, out_dir: Path,
                        login_timeout: float) -> None:
    """E2 — wait-login + inject thay 3 stage GUI.

    Chờ response 0x72/0x0002 đầu tiên (boot sync xong; heartbeat muộn hơn ~2.6s
    nên không dùng), +0.5s cho nốt boot block, rồi inject 0x000b (snapshot 89
    node) + 0x001b (bảng 4 phe) từ Home — 0 click, không phụ thuộc screen.
    """
    await wait_login(page, router, out_dir, login_timeout)
    await asyncio.sleep(0.5)  # let the rest of the boot block land
    _h, body = await router.inject(page, SEA_MODULE, BATTLEFIELD_CMD, [])
    if router.map_snapshot is None:  # route() parse sẵn rồi; fallback cho chắc
        router.map_snapshot = parse_map_snapshot(body)
    _h, body = await router.inject(page, SEA_MODULE, STANDINGS_CMD, [])
    standings = parse_standings(body)
    write_json(out_dir / "standings.json", standings)
    print(f"[entry] payload: fuel={[(r.get('f1'), r.get('f2')) for r in standings]}",
          flush=True)


async def wait_snapshot(page: Page, router: CrawlRouter, out_dir: Path) -> MapSnapshot:
    """Wait for the 0x72/0x000c snapshot (pushed by either entry) -> map-snapshot.json."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SNAPSHOT_TIMEOUT
    while router.map_snapshot is None and loop.time() < deadline:
        await asyncio.sleep(0.5)
    if router.map_snapshot is None:
        await fail_with_screenshot(page, out_dir, "no-snapshot",
                                   f"no 0x72/0x000c snapshot within {SNAPSHOT_TIMEOUT}s")
    snapshot = router.map_snapshot
    assert snapshot is not None
    print(f"[snapshot] {len(snapshot['nodes'])} nodes, owners={snapshot['owner_counts']}",
          flush=True)
    write_json(out_dir / "map-snapshot.json", snapshot)
    return snapshot


async def crawl_nodes(page: Page, router: CrawlRouter, out_dir: Path,
                      node_ids: list[int], boards: bool = True) -> dict[str, int]:
    """Per node: state (0x72/0x0011) + board 118 -> node-states.jsonl, node-boards.jsonl.

    boards=False pulls the state only (no node-boards.jsonl). Lines are flushed
    per node so a crash mid-crawl keeps what was pulled.
    """
    logged_at = datetime.now().astimezone().isoformat()
    counts = {"states": 0, "boards": 0, "throttle_retries": 0}
    boards_file = ((out_dir / "node-boards.jsonl").open("w", encoding="utf-8")
                   if boards else nullcontext())
    with (out_dir / "node-states.jsonl").open("w", encoding="utf-8") as states_fh, \
            boards_file as boards_fh:
        for node_id in node_ids:
            header, body, retries = await inject_retrying(
                page, router, SEA_MODULE, NODE_STATE_CMD, [(1, node_id)], state_throttled)
            counts["throttle_retries"] += retries
            state = parse_node_state(body, node_id)
            _ = states_fh.write(json.dumps(
                {**state, "compress": header["status"], "logged_at": logged_at},
                ensure_ascii=False) + "\n")
            states_fh.flush()
            counts["states"] += 1
            router.node_states[node_id] = state
            if not boards:
                await asyncio.sleep(REQUEST_PACE)
                continue

            assert boards_fh is not None
            header, body, retries = await inject_retrying(
                page, router, RANK_MODULE, RANK_CMD,
                [(1, RANK_NODE), (2, node_id)], board_throttled)
            counts["throttle_retries"] += retries
            compress = header["status"] == 1
            router.board_bodies[(RANK_NODE, node_id)] = (body, compress)
            _ = boards_fh.write(json.dumps(
                {"kind": "node", "node_id": node_id, "compress": compress,
                 "body_b64": base64.b64encode(body).decode(), "logged_at": logged_at},
                ensure_ascii=False) + "\n")
            boards_fh.flush()
            counts["boards"] += 1
            await asyncio.sleep(REQUEST_PACE)
    print(f"[crawl] {counts['states']} node states, {counts['boards']} boards, "
          + f"{counts['throttle_retries']} throttle retries", flush=True)
    return counts


async def fetch_global_boards(page: Page, router: CrawlRouter) -> None:
    """Faction (116) + player (117) boards into router.board_bodies, keyed (kind, 0)."""
    for kind in (RANK_FACTION, RANK_PLAYER):
        header, body = await router.inject(page, RANK_MODULE, RANK_CMD, [(1, kind)])
        router.board_bodies[(kind, 0)] = (body, header["status"] == 1)


async def fetch_guild_names(page: Page, router: CrawlRouter, out_dir: Path,
                            faction_details: dict[int, FactionDetail]) -> None:
    """Guild brief for every guild in faction_details -> guild-names.json."""
    guild_ids = sorted({g["guild_id"]
                        for detail in faction_details.values()
                        for g in detail["guilds"]} |
                       {int(gid) for gid in (router.map_snapshot["guild_roster"] if router.map_snapshot is not None else {})})
    write_json(out_dir / "guild-names.json",
               await fetch_guild_briefs(page, router, guild_ids))


async def decode_all_boards(page: Page, router: CrawlRouter, out_dir: Path) -> dict[tuple[int, int], Board]:
    """Every collected board through the game runtime -> boards-decoded.json."""
    decoded = await decode_boards(page, router.board_bodies)
    write_json(out_dir / "boards-decoded.json", {str(k): v for k, v in decoded.items()})
    return decoded


async def fetch_players(page: Page, router: CrawlRouter, out_dir: Path,
                        roster_ids: set[str]) -> None:
    """Build-time player briefs for the entire event roster -> players.jsonl."""
    _ = await fetch_player_briefs(
        page, router, sorted(roster_ids, key=int))
    with (out_dir / "players.jsonl").open("w", encoding="utf-8") as fh:
        for player_id in sorted(router.briefs):
            _ = fh.write(json.dumps(router.briefs[player_id], ensure_ascii=False) + "\n")


def rollup_factions(states: dict[int, NodeState]) -> dict[int, int]:
    totals: dict[int, int] = {}
    for state in states.values():
        for faction, score in state["faction_scores"].items():
            totals[faction] = totals.get(faction, 0) + score
    return totals


async def run_boss_crawl(page: Page, router: CrawlRouter, out_dir: Path) -> dict[str, object]:
    """Snapshot -> per-node state only (boss = state key ``art``) -> summary.json.

    Boards, guilds and briefs are skipped: the node-boss table is all this run
    feeds.
    """
    snapshot = await wait_snapshot(page, router, out_dir)
    node_ids = sorted(n["id"] for n in snapshot["nodes"])
    counts = await crawl_nodes(page, router, out_dir, node_ids, boards=False)
    summary: dict[str, object] = {
        "nodes": len(node_ids),
        **counts,
        "bosses": sum(1 for state in router.node_states.values() if state.get("art")),
    }
    write_json(out_dir / "summary.json", summary)
    return summary


async def run_crawl(page: Page, router: CrawlRouter, out_dir: Path, *,
                    server: str, event_start: str, cache_root: Path = CACHE_ROOT,
                    rebuild_info: bool = False) -> dict[str, object]:
    """Snapshot -> per-node pulls -> top boards -> guilds -> name briefs -> summary.json."""
    cached = None if rebuild_info else load_info(event_start, server, cache_root)
    snapshot = await wait_snapshot(page, router, out_dir)
    node_ids = sorted(n["id"] for n in snapshot["nodes"])
    counts = await crawl_nodes(page, router, out_dir, node_ids)
    await fetch_global_boards(page, router)
    faction_details = await fetch_faction_details(page, router, out_dir)
    decoded = await decode_all_boards(page, router, out_dir)
    # Bosses may need extending as locked nodes open, independently of identity cache.
    from sea_socket.report import write_node_bosses
    _ = write_node_bosses(out_dir, server, event_start, cache_root)
    if cached is None:
        await fetch_guild_names(page, router, out_dir, faction_details)
        roster_ids = {str(pid) for members in snapshot["guild_roster"].values() for pid in members}
        await fetch_players(page, router, out_dir, roster_ids)
        cached = info_from_run(out_dir, event_start, server)
        save_info(cached, cache_root)
        print(f"[cache] created {event_start}/{server}: {len(cached['briefs'])} briefs", flush=True)
    else:
        missing = player_ids_from_boards(decoded, contributed_only=True) - cached["briefs"].keys()
        if missing:
            await fetch_players(page, router, out_dir, missing)
            updated = supplement_briefs(
                cached, [router.briefs[pid] for pid in sorted(missing, key=int)
                         if pid in router.briefs]
            )
            added = len(updated["briefs"]) - len(cached["briefs"])
            if added:
                save_info(updated, cache_root)
                cached = updated
            print(f"[cache] {len(missing)} missing contributors: added {added} briefs; "
                  + f"{len(missing) - added} still missing", flush=True)
        else:
            print(f"[cache] reused {event_start}/{server}; no missing contributor briefs", flush=True)

    summary: dict[str, object] = {
        "nodes": len(node_ids),
        **counts,
        "briefs": len(cached["briefs"]),
        "info_cache": f"{event_start}/{server}",
        "owner_counts": snapshot["owner_counts"],
        "per_faction_scores": rollup_factions(router.node_states),
    }
    write_json(out_dir / "summary.json", summary)
    return summary
