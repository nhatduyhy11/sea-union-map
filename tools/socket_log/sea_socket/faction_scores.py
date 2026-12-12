"""Validate faction guild rosters and compare their totals with node scores."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import cast

from sea_socket import protocol
from sea_socket.data_types import FactionDetail, GuildScores, NodeScores

parse_faction_detail = cast(Callable[[bytes], FactionDetail], protocol.parse_faction_detail)

FACTION_IDS = (1, 2, 3, 4)


def valid_guild_score(guild_id: object, score: object) -> bool:
    return (isinstance(guild_id, int) and guild_id > 0
            and isinstance(score, int) and score >= 0)


def invalid_faction_detail(_header: object, body: bytes, *, faction_id: int, node_total: int) -> bool:
    try:
        detail = parse_faction_detail(body)
        if detail["faction"] != faction_id:
            return True
        rows = detail["guilds"]
        if any(not valid_guild_score(row["guild_id"], row["score"])
               for row in rows):
            return True
        if len({row["guild_id"] for row in rows}) != len(rows):
            return True
        return not rows and node_total > 0
    except (ValueError, TypeError):
        return True


def faction_guilds(crawl: Path) -> GuildScores:
    path = crawl / "guild-scores.json"
    if not path.exists():
        return {}
    raw = cast(dict[str, object], json.loads(path.read_text(encoding="utf-8")))
    factions = cast(dict[str, FactionDetail], raw.get("factions", raw))
    if set(factions) != {"1", "2", "3", "4"}:
        raise SystemExit("guild scores must contain all four factions")
    result: GuildScores = {}
    for fid, detail in factions.items():
        if detail.get("faction") != int(fid):
            raise SystemExit(f"guild scores faction identity mismatch: requested {fid}")
        rows = [[g["guild_id"], g["score"]] for g in detail.get("guilds", [])]
        if (any(not valid_guild_score(gid, score) for gid, score in rows)
                or len({gid for gid, _score in rows}) != len(rows)):
            raise SystemExit(f"invalid guild score rows for faction {fid}")
        result[fid] = rows
    return result


def validate_faction_scores(guilds: GuildScores, node_scores: NodeScores | None) -> None:
    """Reject missing rosters with known activity; report totals collected at different times."""
    for fid in ("1", "2", "3", "4"):
        rows = guilds.get(fid, [])
        node_total = sum(scores.get(fid, 0) for scores in (node_scores or {}).values())
        guild_total = sum(score for _gid, score in rows)
        if node_total > 0 and not rows:
            raise SystemExit(f"faction {fid}: missing guild scores with node score {node_total}")
        print(f"[validate] faction {fid}: guilds={len(rows)}, "
              + f"guild_score={guild_total}, node_score={node_total}", flush=True)
        if node_scores is not None and node_total != guild_total:
            print(f"[warning] faction {fid}: guild/node score mismatch "
                  + f"({guild_total} vs {node_total}); check capture timing", flush=True)

