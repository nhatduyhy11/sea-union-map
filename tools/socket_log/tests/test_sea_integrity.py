"""Portable regressions for reply collisions and incomplete faction snapshots."""

import asyncio
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock, create_autospec, patch

from playwright.async_api import Page

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capture.frames import FrameWriter
from core.decode import encode_varint
from sea_socket.crawl.factions import fetch_faction_details
from sea_socket.crawl.router import CrawlRouter, state_throttled
from sea_socket.data_types import FactionDetail
from sea_socket.faction_scores import faction_guilds, validate_faction_scores
from sea_socket.protocol import build_request
from sea_socket.report import (
    BASE_DIR,
    dump_run,
)


def response(seq: int, module: int, command: int, body: bytes = b"") -> bytes:
    header = bytes([seq, 1, 1, module]) + command.to_bytes(2, "big") + b"\x00"
    return struct.pack(">H", len(header) + len(body)) + header + body


def detail_body(faction: int, with_guild: bool = True) -> bytes:
    inner = b"\x08" + encode_varint(faction) + b"\x18\x01\x28\x01"
    if with_guild:
        inner += b"\x12\x04\x08\x64\x10\x0a"
    return b"\x12" + encode_varint(len(inner)) + inner


class RouterTests(unittest.IsolatedAsyncioTestCase):
    def test_own_guild_reply_without_info_sets_no_guild(self):
        for name, body, expected in (
            ("guildless", b"\x08\x00\x2a\x02\x08\x01", True),
            ("in guild", b"\x08\x00\x12\x02\x08\x01\x1a\x02\x08\x01", False),
            ("unreadable", b"\xff", False),
        ):
            with self.subTest(name):
                router = CrawlRouter(cast(FrameWriter, create_autospec(FrameWriter, instance=True)))
                router.route("R", response(1, 0x24, 0x0012, body))
                self.assertIs(router.no_guild, expected)

    async def test_unrelated_replies_leave_request_pending(self):
        for module, cmd, wrong_module, wrong_cmd in (
            (0x72, 0x24, 0x24, 0x34),
            (0x72, 0x11, 0x02, 0x09),
            (0x0c, 0x02, 0x0c, 0x04),
            (0x0d, 0x1f, 0x24, 0x20),
            (0x24, 0x35, 0x72, 0x36),
        ):
            with self.subTest(module=module, cmd=cmd):
                router = CrawlRouter(cast(FrameWriter, create_autospec(FrameWriter, instance=True)))

                async def deliver(_script: str, request: list[int], router: CrawlRouter = router,
                                  module: int = module, cmd: int = cmd,
                                  wrong_module: int = wrong_module, wrong_cmd: int = wrong_cmd) -> bool:
                    seq = request[5]
                    router.route("R", response(seq, wrong_module, wrong_cmd))
                    self.assertEqual(len(router.pending), 1)
                    self.assertFalse(next(iter(router.pending.values())).done())
                    router.route("R", response(seq, module, cmd + 1, b"\x08\x00"))
                    return True

                page = cast(Page, create_autospec(Page, instance=True))
                page.evaluate = AsyncMock(side_effect=deliver)
                header, _body = await router.send(
                    page, lambda seq, module=module, cmd=cmd: build_request(module, cmd, seq, []), "test")
                self.assertEqual((header["module"], header["cmd"]), (module, cmd + 1))
                self.assertFalse(router.pending)

    async def test_pending_cleanup_on_failure_timeout_and_cancel(self):
        for mode in ("send_false", "send_error", "timeout", "cancel"):
            with self.subTest(mode=mode):
                router = CrawlRouter(cast(FrameWriter, create_autospec(FrameWriter, instance=True)))
                started = asyncio.Event()

                async def send(_script: str, _request: list[int],
                               started: asyncio.Event = started, mode: str = mode) -> bool:
                    started.set()
                    if mode == "send_error":
                        raise RuntimeError("transport failed")
                    return mode != "send_false"

                page = cast(Page, create_autospec(Page, instance=True))
                page.evaluate = AsyncMock(side_effect=send)
                with patch("sea_socket.crawl.router.INJECT_TIMEOUT", 0.01):
                    task = asyncio.create_task(router.inject(page, 0x72, 0x24, []))
                    if mode == "cancel":
                        _ = await started.wait()
                        _ = task.cancel()
                    with self.assertRaises((RuntimeError, asyncio.CancelledError)):
                        _ = await task
                self.assertFalse(router.pending)

    def test_state_requires_node_blob(self):
        self.assertTrue(state_throttled({}, b"\x10\x01"))
        self.assertFalse(state_throttled({}, b"\x12\x02\x08\x01"))


class FactionTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_response_retries_then_succeeds(self):
        router = cast(CrawlRouter, create_autospec(CrawlRouter, instance=True))
        router.node_states = {1: {"id": 1, "art": None, "faction_scores": {3: 10}}}
        bodies = [detail_body(1), detail_body(2), b"\x08\x00",
                  detail_body(3, False), detail_body(3), detail_body(4)]
        router.inject = AsyncMock(side_effect=[({}, body) for body in bodies])
        with tempfile.TemporaryDirectory() as tmp, patch(
            "sea_socket.crawl.factions.asyncio.sleep", new=AsyncMock()
        ):
            result = await fetch_faction_details(cast(Page, object()), router, Path(tmp))
            self.assertEqual(len(result[3]["guilds"]), 1)
            self.assertEqual(router.inject.await_count, 6)

    async def test_exhausted_retries_do_not_overwrite_roster(self):
        router = cast(CrawlRouter, create_autospec(CrawlRouter, instance=True))
        router.node_states = {}
        router.inject = AsyncMock(return_value=({}, detail_body(2)))
        with tempfile.TemporaryDirectory() as tmp, patch(
            "sea_socket.crawl.factions.asyncio.sleep", new=AsyncMock()
        ):
            target = Path(tmp) / "guild-scores.json"
            _ = target.write_text("existing")
            with self.assertRaisesRegex(RuntimeError, "faction 1"):
                _ = await fetch_faction_details(cast(Page, object()), router, Path(tmp))
            self.assertEqual(target.read_text(encoding="utf-8"), "existing")
            self.assertEqual(router.inject.await_count, 6)


class ExportTests(unittest.TestCase):
    def test_empty_roster_with_activity_is_rejected(self):
        with self.assertRaisesRegex(SystemExit, "faction 3"):
            validate_faction_scores({"3": []}, {"1": {"3": 10}})

    def test_zero_activity_and_timing_difference_are_supported(self):
        validate_faction_scores({str(f): [] for f in range(1, 5)}, {})
        validate_faction_scores({"3": [[100, 9]]}, {"1": {"3": 10}})

    def test_export_rejects_missing_roster_before_replacing_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = list(BASE_DIR)
            config = {"CampGVGLO": {
                str(i): {"_name": name, "_type": 1, "_pointRequire": 0}
                for i, name in enumerate(names, 1)
            }}
            _ = (root / "config.json").write_text(json.dumps(config))
            _ = (root / "map-snapshot.json").write_text(json.dumps({
                "nodes": [{"id": i, "owner": i} for i in range(1, 5)]
            }))
            _ = (root / "meta.json").write_text(json.dumps({
                "server": "590", "event_start": "261207", "started_at": "test"
            }))
            _ = (root / "boards-decoded.json").write_text("{}")
            _ = (root / "node-states.jsonl").write_text(json.dumps({
                "id": 1, "faction_scores": {"3": 10}
            }) + "\n")
            _ = (root / "guild-scores.json").write_text(json.dumps({
                str(f): {"faction": f, "guilds": []} for f in range(1, 5)
            }))
            target = root / "output.json"
            _ = target.write_text("existing snapshot")
            with patch("sea_socket.report.load_info", return_value={
                "briefs": {}, "guildNames": {}, "guildPower": {}
            }):
                with self.assertRaisesRegex(SystemExit, "faction 3"):
                    _ = dump_run(root, config=root / "config.json", out=target)
                self.assertEqual(target.read_text(encoding="utf-8"), "existing snapshot")
                rosters = cast(dict[str, FactionDetail], json.loads((root / "guild-scores.json").read_text(encoding="utf-8")))
                rosters["3"]["guilds"] = [{"guild_id": 100, "score": 10}]
                _ = (root / "guild-scores.json").write_text(json.dumps(rosters))
                _ = dump_run(root, config=root / "config.json", out=target)
                exported = cast(dict[str, dict[str, object]], json.loads(target.read_text(encoding="utf-8")))
                self.assertEqual(exported["factionGuilds"]["3"], [[100, 10]])
                self.assertEqual(list(root.glob(".output.json.*")), [])

    def test_wrong_identity_missing_faction_and_duplicate_guild_are_rejected(self):
        for mode in ("identity", "missing", "duplicate"):
            data: dict[str, dict[str, object]] = {str(f): {"faction": f, "guilds": []} for f in range(1, 5)}
            if mode == "identity":
                data["3"]["faction"] = None
            elif mode == "missing":
                del data["3"]
            else:
                data["3"]["guilds"] = [{"guild_id": 100, "score": 10}] * 2
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _ = (root / "guild-scores.json").write_text(json.dumps(data))
                with self.assertRaises(SystemExit):
                    _ = faction_guilds(root)


if __name__ == "__main__":
    _ = unittest.main()
