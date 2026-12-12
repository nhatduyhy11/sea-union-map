"""Data contracts at the decoded protocol and JSON boundaries."""

from typing import TypedDict


class Header(TypedDict):
    seq: int
    module: int
    cmd: int
    status: int
    flags: str


Reply = tuple[Header, bytes]
GuildScores = dict[str, list[list[int]]]
NodeScores = dict[str, dict[str, int]]
Brief = dict[str, object]


class GuildScore(TypedDict):
    guild_id: int
    score: int


class FactionDetail(TypedDict):
    faction: int | None
    guilds: list[GuildScore]
    city_num: int | None
    rank: int | None
    fight_cap: float | None


class MapNode(TypedDict):
    id: int
    owner: int


class MapSnapshot(TypedDict):
    nodes: list[MapNode]
    owner_counts: dict[int, int]
    guild_roster: dict[int, list[int]]


class NodeState(TypedDict):
    id: int | None
    art: int | None
    faction_scores: dict[int, int]


class BoardRow(TypedDict):
    player_id: str
    rank: int
    score: int
    addition_info: str | dict[str, int] | None


class Board(TypedDict):
    rows: list[BoardRow]


class CacheInfo(TypedDict):
    briefs: dict[str, Brief]
    guildNames: dict[str, str]
    guildPower: dict[str, float]
    guildRoster: dict[str, str]


class Metadata(TypedDict):
    server: str
    event_start: str
    started_at: str


class StoredSnapshot(TypedDict):
    nodes: list[MapNode]
    logged_at: str


class StoredNodeState(TypedDict):
    id: int
    art: int | None
    faction_scores: dict[str, int]


class CampConfig(TypedDict):
    _name: str
    _type: int
    _pointRequire: int


class Camp(TypedDict):
    name: str
    type: int
    pointRequire: int
