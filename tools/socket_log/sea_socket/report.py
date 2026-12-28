"""Dump a sea-crawl run + CampGVG config as pure JSON for the FE.

Python chỉ nhả data thuần — KHÔNG sinh code. Mọi join (game-id → layout-id,
faction → hướng) là việc của adapter FE ``src/data/sea-live.ts``.

Mặc định dump vào ``public/sea-live-dev.json`` — gitignored, FE dev server
fetch lúc runtime (crawl xong, refresh browser là thấy). Để ship snapshot
chính thức vào bundle, chỉ đích ``--out src/data/sea-live.json``.

Đây là CLI re-dump độc lập; ``crawler.py --dump`` (mặc định bật) gọi cùng
hàm :func:`dump_run` ngay sau khi crawl xong — 1 lệnh ra cả raw run lẫn JSON.

Nội dung dump (key → nguồn):

- ``camp``       ← ``campgvg.json`` cạnh module này (baseline CampGVG của BE,
                   committed; extract lại bằng ``config_extract.py`` khi nghi
                   drift — FE không biết file này, data tới FE qua key ``camp``):
                   tên node/_type/_pointRequire, id == server id
- ``owner``      ← ``map-snapshot.json``: game faction id đang giữ từng node
- ``nodeRows``   ← ``boards-decoded.json``: [gameNodeId, playerId, score, campId]
                   (server cắt top-20/node — chỉ dùng cho danh sách player)
- ``nodeFactionScores`` ← ``node-states.jsonl`` (0x72/0x0012 f2): gameNodeId →
                   {campId: điểm} — tổng điểm từng phe tại node do server tính
                   (không cắt); run không có file thì bỏ key, FE cộng nodeRows
- ``playerBoard`` ← ``boards-decoded.json`` (117, 0): [rank, playerId, score, campId]
                   (BXH điểm server top-200 — nguồn sự thật tab Cá nhân)
- ``fuel``        ← ``standings.json`` (0x72/0x001c): factionId → Tổng Nhiên Liệu
                   phe (cột "Tổng Nhiên Liệu" bảng BXH Phe); run cũ không có
                   file thì bỏ key, FE coi như không có nhiên liệu
- ``factionGuilds`` ← ``guild-scores.json`` (0x72/0x0025): factionId →
                   [[guildId, điểm ST], ...] sort giảm dần (tab Phe)
- ``eventStart``, ``server`` ← meta.json: cache identity
- Guild/player info is stored exclusively in event-cache/<eventStart>/<server>/info.json;
  it is not embedded in this dump. Missing cache is an error, missing brief is valid.
- ``baseDir``    ← tên 4 đảo base → hướng trên layout (specs/map-*.PNG)
- ``snapshotAt`` ← ``map-snapshot.json``: logged_at (nếu có)

Boss node KHÔNG nằm trong dump: boss của node cố định theo (đợt event × cụm)
nên ghi một file riêng ``src/data/event-cache/<event-start>/<server>/bosses.json``
(gameNodeId → monsterId, từ key ``art`` của ``node-states.jsonl``). ``--snapshot``
ghi kèm file này nếu chưa có; có rồi thì chỉ đối chiếu, lệch là dừng —
boss đổi giữa đợt nghĩa là quy luật cố định 7 ngày sai, cần xem lại tay.

Usage:
    # Dev: dump vào public/ (gitignored), refresh browser để xem
    uv run python tools/socket_log/sea_socket/report.py \
        --crawl .tmp/sea-crawl/<run>
    # Ship: bake snapshot chính thức vào bundle
    uv run python tools/socket_log/sea_socket/report.py \
        --crawl .tmp/sea-crawl/<run> \
        --out src/data/sea-live.json
    # Snapshot lịch sử theo ngày event → src/data/snapshots/<YYMMDD>/<server>.json
    uv run python tools/socket_log/sea_socket/report.py \
        --crawl .tmp/sea-crawl/<run> --snapshot [--server 590]
    # Chỉ ghi/đối chiếu bảng boss node (backfill từ run cũ, không đụng snapshot)
    uv run python tools/socket_log/sea_socket/report.py \
        --crawl .tmp/sea-crawl/<run> --node-bosses --server 590

Snapshot (``--snapshot``) — ngày quy theo thời điểm CHẠY SCRIPT (giờ VN):
trong khung chiến trường 10:00~22:00 là ngày hôm đó; từ 22:00 tới trước
10:00 hôm sau (ngoài khung) tính là ngày trước. Cùng rule với FE
``src/data/eventCalendar.ts``. Cụm và đợt đọc từ ``meta.json``; ``--server`` chỉ được dùng nếu khớp metadata.
"""

import argparse
import json
import re
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from io import TextIOWrapper
from pathlib import Path
from typing import cast

cast(TextIOWrapper, sys.stdout).reconfigure(encoding="utf-8", errors="replace")
cast(TextIOWrapper, sys.stderr).reconfigure(encoding="utf-8", errors="replace")

# Defaults neo vào repo root (không phụ thuộc cwd khi gọi từ nơi khác).
REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_BASELINE = Path(__file__).resolve().parent / "campgvg.json"
DEV_DUMP_OUT = REPO_ROOT / "public/sea-live-dev.json"
SNAPSHOT_ROOT = REPO_ROOT / "src/data/snapshots"
from sea_socket import event_cache
from sea_socket.data_types import (
    Board,
    CacheInfo,
    Camp,
    CampConfig,
    Metadata,
    NodeScores,
    StoredNodeState,
    StoredSnapshot,
)
from sea_socket.event_cache import ROOT as CACHE_ROOT

atomic_json = cast(Callable[[Path, object], None], event_cache.atomic_json)
load_info = cast(Callable[[str, str, Path], CacheInfo | None], event_cache.load_info)
from sea_socket.faction_scores import faction_guilds, validate_faction_scores

VN_TZ = timezone(timedelta(hours=7))
BATTLE_OPEN_HOUR = 10


def event_day(at: datetime | None = None) -> str:
    """Day key YYMMDD của snapshot: ngày lịch của (t − 10h) theo giờ VN.

    22:00 → trước 10:00 hôm sau quy về ngày trước (ngoài khung chiến trường);
    10:00~22:00 là ngày hôm đó.
    """
    at = (at or datetime.now(VN_TZ)).astimezone(VN_TZ)
    return (at - timedelta(hours=BATTLE_OPEN_HOUR)).strftime("%y%m%d")


def snapshot_out(server: str,
                 at: datetime | None = None) -> Path:
    return SNAPSHOT_ROOT / event_day(at) / f"{server}.json"

# game faction id → map direction — read off the 4 base rows (ids 1..4) whose
# corner positions identify them on the spec screenshots.
BASE_DIR = {
    "Vịnh Thao Thiết": "east",      # right-middle edge (specs/map-right.PNG)
    "Long Khư U Ám": "south",       # bottom-center (specs/map-mid.PNG)
    "Thần Tự Lấp Lánh": "north",    # top-center (specs/map-mid.PNG)
    "Thánh Đảo Lạnh Giá": "west",   # left-middle edge (specs/map-base.PNG)
}


def load_boards_decoded(crawl: Path) -> dict[str, Board]:
    return cast(dict[str, Board], json.loads((crawl / "boards-decoded.json").read_text(encoding="utf-8")))


def node_rows(boards: dict[str, Board]) -> list[list[int]]:
    rows: list[list[int]] = []
    for key, board in boards.items():
        m = re.fullmatch(r"\(118, (\d+)\)", key)
        if not m:
            continue
        node_id = int(m.group(1))
        for row in board["rows"]:
            info = row.get("addition_info")
            if isinstance(info, str):
                info = cast(dict[str, int], json.loads(info))
            camp = (info or {}).get("campId")
            if camp is None:
                continue
            rows.append([node_id, int(row["player_id"]), row["score"], camp])
    rows.sort()
    return rows


def layout_id_of(camp: Camp) -> str | None:
    if camp["type"] == 1:
        return None
    if camp["type"] == 5:
        return "4"
    m = re.search(r"(\d+-\d+)(?!.*\d+-\d+)", camp["name"])
    return m.group(1) if m else None


def player_board(boards: dict[str, Board]) -> list[list[int | None]]:
    board = boards.get("(117, 0)", {"rows": []})
    rows: list[list[int | None]] = []
    for row in board.get("rows", []):
        info = row.get("addition_info")
        camp = int(info) if isinstance(info, str) and info.isdigit() else None
        rows.append([row["rank"], int(row["player_id"]), row["score"], camp])
    rows.sort()
    return rows


def node_faction_scores(crawl: Path) -> NodeScores | None:
    """node-states.jsonl (0x72/0x0012 f2) — điểm 4 phe tại từng node. Node bị
    khoá/parse rỗng thì bỏ (FE tự cộng nodeRows cho node đó); run không có file
    → None để dump bỏ hẳn key."""
    path = crawl / "node-states.jsonl"
    if not path.exists():
        return None
    scores: NodeScores = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            state = cast(StoredNodeState, json.loads(line))
            if state.get("faction_scores"):
                scores[str(state["id"])] = state["faction_scores"]
    return scores


def node_bosses(crawl: Path) -> dict[str, int] | None:
    """node-states.jsonl key ``art`` = ``monsterId`` (0x72/0x0012 cityInfo f4):
    gameNodeId → boss của node. Node bị khoá không có boss thì bỏ; run không
    có file → None."""
    path = crawl / "node-states.jsonl"
    if not path.exists():
        return None
    bosses: dict[str, int] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            state = cast(StoredNodeState, json.loads(line))
            if state.get("art"):
                boss = state["art"]
                assert boss is not None
                bosses[str(state["id"])] = boss
    return bosses


def write_node_bosses(crawl: Path, server: str, event_start: str,
                      cache_root: Path = CACHE_ROOT) -> Path | None:
    """Ghi ``event-cache/<event-start>/<server>/bosses.json`` nếu chưa có; có rồi thì
    đối chiếu với run — node nào lệch boss là ``SystemExit`` (không ghi đè)."""
    bosses = node_bosses(crawl)
    if not bosses:
        print(f"[node-bosses] {crawl}: không có node-states.jsonl — bỏ qua")
        return None
    out = cache_root / event_start / server / "bosses.json"
    if out.exists():
        known = cast(dict[str, int], json.loads(out.read_text(encoding="utf-8")))
        diff = sorted(int(k) for k in bosses.keys() & known.keys()
                       if bosses[k] != known[k])
        if diff:
            raise SystemExit(
                f"[node-bosses] {out}: boss lệch ở node {diff} — run "
                + f"{crawl} không cùng cụm/đợt, hoặc boss đổi giữa đợt")
        missing = bosses.keys() - known.keys()
        if not missing:
            print(f"[node-bosses] {out}: khớp {len(bosses)} node")
            return out
        bosses = {**known, **bosses}
    atomic_json(out, dict(sorted(bosses.items(), key=lambda kv: int(kv[0]))))
    print(f"[node-bosses] {out}: {len(bosses)} node")
    return out


def camp_fuel(crawl: Path) -> dict[str, float] | None:
    """standings.json (0x72/0x001c, parse_standings) — Tổng Nhiên Liệu từng
    phe (f2). Run cũ / payload entry lỗi không có file → None để dump bỏ hẳn
    key; FE hiển thị "—" và không highlight theo nhiên liệu."""
    path = crawl / "standings.json"
    if not path.exists():
        return None
    raw = cast(list[dict[str, float]], json.loads(path.read_text(encoding="utf-8")))
    return {str(row["f1"]): row["f2"] for row in raw if "f2" in row}


def dump_run(crawl: Path, config: Path = CONFIG_BASELINE,
             out: Path = DEV_DUMP_OUT, *, cache_root: Path = CACHE_ROOT) -> Path:
    """Transform 1 raw run + config baseline thành JSON cho FE, ghi ra ``out``.

    Được gọi từ CLI của module này và từ ``crawler.py --dump`` sau khi crawl.
    Cross-checks raise ``SystemExit`` khi join hỏng — raw run vẫn còn nguyên
    trên đĩa để chạy lại sau khi xử lý nguyên nhân.
    """
    if not config.exists():
        raise SystemExit(
            f"config baseline missing: {config}\n"
            + "  extract lại: uv run python tools/socket_log/config_extract.py "
            + f"--table CampGVGLO --out {config}")
    snapshot = cast(StoredSnapshot, json.loads(
        (crawl / "map-snapshot.json").read_text(encoding="utf-8")))
    owner = {n["id"]: n["owner"] for n in snapshot["nodes"]}
    boards = load_boards_decoded(crawl)
    meta = cast(Metadata, json.loads((crawl / "meta.json").read_text(encoding="utf-8")))
    server = meta.get("server")
    event_start = meta.get("event_start")
    if not server or not event_start:
        raise SystemExit("run metadata requires server and event_start")
    info = load_info(event_start, server, cache_root)
    if info is None:
        raise SystemExit(f"missing Sea info cache {event_start}/{server}; crawl to create it")
    briefs = info["briefs"]
    guild_names = info["guildNames"]
    guild_power = info["guildPower"]
    camp_raw = cast(dict[str, dict[str, CampConfig]], json.loads(config.read_text(encoding="utf-8")))["CampGVGLO"]
    camp: dict[int, Camp] = {
        int(rid): {
            "name": row["_name"],
            "type": row["_type"],
            "pointRequire": row["_pointRequire"],
        }
        for rid, row in camp_raw.items()
        if not rid.startswith("_")
    }

    # Cross-checks that catch a stale join before it ships.
    missing_base = [n for n in BASE_DIR
                    if n not in {c["name"] for c in camp.values()}]
    if missing_base:
        raise SystemExit(f"base names not in CampGVG: {missing_base}")
    base_dirs = {owner[game_id]: dir_ for game_id, c in camp.items()
                 if (dir_ := BASE_DIR.get(c["name"])) is not None}
    if sorted(base_dirs) != [1, 2, 3, 4]:
        raise SystemExit(f"base owners unexpected: {base_dirs}")
    unmatched = [gid for gid in owner if gid not in
                 {g for g, c in camp.items() if layout_id_of(c)} |
                 {g for g, c in camp.items() if c["type"] == 1}]
    if unmatched:
        raise SystemExit(f"snapshot nodes without layout id: {unmatched}")

    rows = node_rows(boards)
    board_rows = player_board(boards)
    guilds_by_faction = faction_guilds(crawl)
    known = {pid for _g, pid, _s, _c in rows}
    # briefs key là str (JSON), pid là int — trừ khác kiểu thì unnamed luôn bằng cả tập
    unnamed = sorted(known - {int(k) for k in briefs})
    payload: dict[str, object] = {
        "snapshotAt": snapshot.get("logged_at") or meta["started_at"],
        "camp": {str(g): c for g, c in camp.items()},
        "owner": {str(g): o for g, o in owner.items()},
        "nodeRows": rows,
        "playerBoard": board_rows,
        "factionGuilds": {str(f): g for f, g in guilds_by_faction.items()},
        "eventStart": event_start,
        "server": server,
        "baseDir": BASE_DIR,
    }
    node_scores = node_faction_scores(crawl)
    validate_faction_scores(guilds_by_faction, node_scores)
    if node_scores is not None:
        payload["nodeFactionScores"] = node_scores
    fuel = camp_fuel(crawl)
    if fuel is not None:
        payload["fuel"] = fuel
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(out, payload)
    print(f"[sea-to-ui] {out}: {len(camp)} camp rows, {len(owner)} owners, "
          + f"{len(rows)} contribution rows, {len(board_rows)} playerBoard rows, "
          + f"{len(node_scores or {})} node faction scores, {len(fuel or {})} fuel rows, "
          + f"{sum(len(g) for g in guilds_by_faction.values())} guild scores, "
          + f"{len(guild_names)} guild names, {len(guild_power)} guild powers, "
          + f"{len(briefs)} briefs, "
          + f"{len(unnamed)} players without brief")
    return out


class Arguments(argparse.Namespace):
    crawl: Path = Path()
    config: Path = CONFIG_BASELINE
    out: Path = DEV_DUMP_OUT
    server: str | None = None
    snapshot: bool = False
    node_bosses: bool = False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("--crawl", required=True, type=Path,
                        help="Run dir của crawler (.tmp/sea-crawl/<run>)")
    _ = parser.add_argument("--config", default=CONFIG_BASELINE, type=Path,
                        help="Baseline CampGVG (mặc định campgvg.json cạnh module "
                             + "này, đã committed; truyền file extract riêng khi so drift)")
    target = parser.add_mutually_exclusive_group()
    _ = target.add_argument("--out", default=DEV_DUMP_OUT, type=Path,
                        help="Đích JSON cho FE (mặc định public/sea-live-dev.json)")
    _ = target.add_argument("--snapshot", action="store_true",
                        help="Ghi snapshot lịch sử vào src/data/snapshots/<YYMMDD>/"
                             + "<server>.json (ngày theo rule 10:00~22:00), "
                             + "kèm bảng boss node")
    _ = target.add_argument("--node-bosses", action="store_true",
                        help="Chỉ ghi/đối chiếu src/data/event-cache/"
                             + "<event-start>/<server>/bosses.json, không dump")
    _ = parser.add_argument("--server", default=None,
                        help="Cụm server của run (mặc định đọc meta.json; override phải khớp)")
    args = parser.parse_args(namespace=Arguments())
    meta = cast(Metadata, json.loads((args.crawl / "meta.json").read_text(encoding="utf-8")))
    server = args.server or meta.get("server")
    if not server or not meta.get("event_start"):
        parser.error("run metadata requires server and event_start")
    if args.server and args.server != meta.get("server"):
        parser.error("--server does not match run metadata")
    if args.node_bosses:
        _ = write_node_bosses(args.crawl, server, meta["event_start"])
        return
    out = snapshot_out(server) if args.snapshot else args.out
    _ = dump_run(args.crawl, args.config, out)
    if args.snapshot:
        _ = write_node_bosses(args.crawl, server, meta["event_start"])


if __name__ == "__main__":
    main()
