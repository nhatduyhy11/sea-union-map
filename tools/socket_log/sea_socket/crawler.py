"""Payload-driven SEA crawler: enumerate the battle map and pull every node by id.

The GUI walkthrough (walkthrough.py) only proves the protocol; this crawler is
the real collector. Entry has two modes:

    payload (mặc định) — wait_login_done (response 0x72/0x0002 đầu tiên) rồi
      inject 0x72/0x000b từ Home: snapshot ~9–13s sau nav, 0 click, không phụ
      thuộc screen/loading; kèm 0x72/0x001b -> standings.json (bảng 4 phe).
    --gui-entry — replay 3 stage cũ (login -> open-sea -> battle-map), fallback.

Sau entry, crawl loop inject per-node requests straight into the game socket,
zero map interaction:

    0x72/0x0011 {f1: id}        -> 0x0012  node state (art, faction ST scores)
    0x0c/0x0002 {f1:118, f2:id} -> 0x0003  node leaderboard (QuickLZ-compressed)
    0x0c/0x0002 {f1:116/117}    -> 0x0003  faction / player leaderboard
    0x0d/0x001f {packed ids}    -> 0x0020  player briefs (name/guild/power)

Engine lives in sea_socket/crawl/ (router, board_codec, briefs, phases); this
file is only the CLI: args, profile lock, session, entry, crawl, dump.

Outputs under --out (default .tmp/sea-crawl/sea-crawl-<ts>-<unique>):
    meta.json            url/profile/started_at + entry mode + logged-in server
    map-snapshot.json    89 nodes {id, owner} + factions + guild roster
    standings.json       0x001c: nhiên liệu/rank/owned 4 phe (payload entry)
    node-states.jsonl    per-node art + faction ST scores
    node-boards.jsonl    per-node leaderboard bodies (b64, evidence)
    guild-scores.json    0x0025 per-faction guild ST totals
    guild-names.json     0x0036 guild briefs (name/members/power)
    boards-decoded.json  every board decoded via the game runtime
    players.jsonl        id -> name/guild/power/server briefs
    summary.json         counts + throttle retries + per-faction score rollup
    screens/FAIL-*.png   evidence when an entry/snapshot wait times out

With --dump (default on) the run is transformed right after crawl via
sea_socket.report.dump_run — one command yields both the raw run and the FE
JSON at public/sea-live-dev.json (refresh browser to see it). --no-dump keeps
just the raw run; report.py stays the standalone CLI to re-dump old runs or
bake src/data/sea-live.json.

--bosses-only stops after the per-node states (no boards/guilds/briefs, no
dump) and writes src/data/event-cache/<event start>/<server>/bosses.json for the
logged-in server via sea_socket.report.write_node_bosses — or only
cross-checks it when the file exists. Bosses are fixed per event and server,
so one run per server per event is enough.

Usage:
    uv run python tools/socket_log/sea_socket/crawler.py --auth-json /path/to/auth.json --acc account@example.com
    uv run python tools/socket_log/sea_socket/crawler.py --profile .tmp/p545
    uv run python tools/socket_log/sea_socket/crawler.py --profile .tmp/p545 --headless
    uv run python tools/socket_log/sea_socket/crawler.py --profile .tmp/p545 --no-dump
    uv run python tools/socket_log/sea_socket/crawler.py --profile .tmp/p545 --gui-entry
    uv run python tools/socket_log/sea_socket/crawler.py --profile .tmp/p545 --dump-out out/other.json
    uv run python tools/socket_log/sea_socket/crawler.py --profile .tmp/pjen --dump-out src/data/snapshots/261030/
    uv run python tools/socket_log/sea_socket/crawler.py --auth-json /path/to/auth.json --acc account@example.com --bosses-only
"""

import argparse
import asyncio
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, Response, WebSocket, async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from browser.auth import is_token_expired, load_auth, verify_game_account
from browser.process_guard import acquire_profile_lock, release_profile_lock
from browser.session import open_game_session
from capture.frames import FrameWriter

from sea_socket.crawl import LOCK_FILENAME
from sea_socket.crawl.phases import payload_entry, run_boss_crawl, run_crawl, wait_login
from sea_socket.crawl.router import CrawlRouter
from sea_socket.event_cache import ROOT as CACHE_ROOT
from sea_socket.event_cache import event_start_for_day
from sea_socket.report import DEV_DUMP_OUT, dump_run, event_day, write_node_bosses
from sea_socket.walkthrough import STAGES, run_stages

# --gui-entry: login -> open-sea -> battle-map; the map-open click is what
# triggers the server's 0x72/0x000c full snapshot the crawl enumerates from.
GUI_ENTRY_STAGES = ("login", "open-sea", "battle-map")
LOGIN_TIMEOUT_SECONDS = 180

# Read only the active character, never another player's cross-server brief.
READ_SERVER_JS = r"""
() => {
  const info = window.__require('PlayerModule').PlayerModule.Ins.playerInfo?.info;
  const server = Number(info?.serverId);
  return Number.isSafeInteger(server) && server > 0 ? String(server) : null;
}
"""


async def read_server(page: Page) -> str | None:
    try:
        server = await page.evaluate(READ_SERVER_JS)
    except PlaywrightError as exc:  # metadata failure must not block an explicit output file
        print(f"[meta] cannot read logged-in server: {exc}", flush=True)
        return None
    print(f"[meta] logged-in server: {server or 'unknown'}", flush=True)
    return server


def resolve_dump_out(out: Path | None, server: str | None) -> Path:
    """A directory (including a new suffixless path) uses the active server name."""
    if out is None:
        return DEV_DUMP_OUT
    if out.is_dir() or not out.suffix:
        if server is None:
            raise SystemExit(
                "[dump] cannot auto-name JSON: logged-in server is unavailable; "
                "pass an explicit file with --dump-out path/name.json")
        return out / f"{server}.json"
    return out


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--profile", help="Persistent profile (default .tmp/p545)")
    source.add_argument("--auth-json", type=Path, help="Read-only SDK localStorage JSON; fresh session")
    parser.add_argument("--acc", help="Exact email key in auth JSON allLoginList.value")
    parser.add_argument("--url", default="https://hauntedroomvnh5.joynetgame.com/")
    parser.add_argument("--out", default=None,
                        help="New output dir (default .tmp/sea-crawl/sea-crawl-<ts>-<unique>)")
    parser.add_argument("--settle", type=float, default=8.0,
                        help="--gui-entry: giây chờ game ổn định trước khi replay stage")
    parser.add_argument("--gui-entry", action="store_true",
                        help="Replay 3 stage GUI cũ (login/open-sea/battle-map) thay "
                             "payload entry mặc định (wait-login + inject, 0 click)")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--browser", default="chrome")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--dump", action=argparse.BooleanOptionalAction, default=True,
                        help="Transform run vừa crawl thành JSON cho FE ngay sau "
                             "khi crawl (mặc định bật; tắt bằng --no-dump)")
    parser.add_argument("--dump-out", default=None, type=Path,
                        help="File JSON hoặc thư mục đích; thư mục (kể cả đường dẫn "
                             "mới không có đuôi file) tự đặt tên <server>.json theo "
                             "acc đăng nhập. Mặc định public/sea-live-dev.json")
    parser.add_argument("--bosses-only", action="store_true",
                        help="Chỉ lấy state từng node (boss), bỏ board/guild/brief và "
                             "dump; ghi/đối chiếu src/data/event-cache/<event-start>/"
                             "<server>/bosses.json theo server của acc đăng nhập")
    parser.add_argument("--rebuild-info-cache", action="store_true",
                        help="Chủ động lấy lại toàn bộ guild/player info của đợt/cụm")
    parser.add_argument("--expect-server", help="Abort before crawl if logged-in server differs")
    parser.add_argument("--event-start", default=None,
                        help="Override ngày đầu đợt YYMMDD (mặc định theo lịch event FE)")
    parser.add_argument("--cache-root", type=Path, default=CACHE_ROOT,
                        help="Root cache Sea; dùng đường dẫn tạm để kiểm tra lần tạo đầu")
    args = parser.parse_args()
    if args.bosses_only and args.dump_out is not None:
        parser.error("--bosses-only does not dump; drop --dump-out")
    if args.auth_json is not None and not args.acc:
        parser.error("--auth-json requires --acc")
    if args.acc and args.auth_json is None:
        parser.error("--acc requires --auth-json")
    if args.auth_json is None and args.profile is None:
        args.profile = ".tmp/p545"
    return args


def write_meta(out_dir: Path, args: argparse.Namespace, started_at: datetime,
               entry_stages: list[tuple[str, list[str]]],
               server: str | None = None) -> None:
    (out_dir / "meta.json").write_text(json.dumps({
        "url": args.url, "profile": args.profile,
        "session": "fresh-auth" if args.auth_json is not None else "persistent",
        "started_at": started_at.isoformat(),
        "entry": "gui" if args.gui_entry else "payload",
        "stages": [name for name, _ in entry_stages],
        "server": server,
        "event_start": args.event_start,
    }, indent=2), encoding="utf-8")


async def main() -> None:
    args = parse_args()
    if args.event_start is None:
        args.event_start = event_start_for_day(event_day())
    try:
        auth = load_auth(args.auth_json, args.acc) if args.auth_json is not None else None
    except (ValueError, TypeError) as exc:
        raise SystemExit(f"[auth] {exc}") from None
    started_at = datetime.now().astimezone()
    profile = Path(args.profile) if args.profile is not None else None
    if profile is not None and not acquire_profile_lock(profile, LOCK_FILENAME):
        print(f"[lock] {profile} is busy ({LOCK_FILENAME} held) — refusing to run")
        return
    try:
        if args.out:
            out_dir = Path(args.out)
            out_dir.mkdir(parents=True, exist_ok=False)
        else:
            root = Path(".tmp/sea-crawl")
            root.mkdir(parents=True, exist_ok=True)
            out_dir = Path(tempfile.mkdtemp(
                prefix=f"sea-crawl-{started_at:%Y%m%d-%H%M%S}-", dir=root,
            ))
        entry_stages = ([stage for stage in STAGES if stage[0] in GUI_ENTRY_STAGES]
                        if args.gui_entry else [])
        write_meta(out_dir, args, started_at, entry_stages)
        writer = FrameWriter(out_dir)
        router = CrawlRouter(writer)

        def on_websocket(ws: WebSocket) -> None:
            print(f"[ws open] {ws.url}", flush=True)
            router.attach(ws, ws.url)

        def on_response(response: Response) -> None:
            if is_token_expired(response):
                router.token_expired = True

        def on_page(page: Page) -> None:
            page.on("websocket", on_websocket)
            if auth is not None:  # a persistent profile can still log in by hand
                page.on("response", on_response)

        async with async_playwright() as playwright, open_game_session(
            playwright, profile=profile, url=args.url,
            on_page=on_page,
            browser=args.browser, headless=args.headless,
            width=args.width, height=args.height,
            auth=auth,
        ) as page:
            if auth is not None:
                await wait_login(page, router, out_dir, LOGIN_TIMEOUT_SECONDS)
                await verify_game_account(page, auth)
            if args.gui_entry:
                await asyncio.sleep(args.settle)
                await run_stages(page, writer, out_dir, entry_stages)
            else:
                await payload_entry(page, router, out_dir, LOGIN_TIMEOUT_SECONDS)
            server = await read_server(page)
            if args.expect_server and server != args.expect_server:
                raise SystemExit(f"Expected server {args.expect_server}, got {server}")
            write_meta(out_dir, args, started_at, entry_stages, server)
            if args.bosses_only:
                if server is None:
                    raise SystemExit("[node-bosses] logged-in server is unavailable; "
                                     f"run kept at {out_dir}")
                summary = await run_boss_crawl(page, router, out_dir)
                print(f"[done] {json.dumps(summary, ensure_ascii=False)}", flush=True)
                write_node_bosses(out_dir, server, args.event_start, args.cache_root)
                return
            dump_out = resolve_dump_out(args.dump_out, server) if args.dump else None
            if server is None:
                raise SystemExit("Cannot select Sea cache without logged-in server")
            summary = await run_crawl(page, router, out_dir, server=server,
                                      event_start=args.event_start, cache_root=args.cache_root,
                                      rebuild_info=args.rebuild_info_cache)
            print(f"[done] {json.dumps(summary, ensure_ascii=False)}", flush=True)
            if args.dump:
                try:
                    dump_run(out_dir, out=dump_out, cache_root=args.cache_root)
                except SystemExit as exc:
                    # Raw run đã an toàn trên đĩa — chỉ nhắc chỗ re-dump.
                    print(f"[dump] transform failed, raw run kept at "
                          f"{out_dir}: {exc}", flush=True)
                    raise
    finally:
        if profile is not None:
            release_profile_lock(profile, LOCK_FILENAME)


if __name__ == "__main__":
    asyncio.run(main())
