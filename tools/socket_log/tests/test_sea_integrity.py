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
from sea_socket.crawl.router import CrawlRouter, state_throttled
from sea_socket.protocol import build_request



def response(seq: int, module: int, command: int, body: bytes = b"") -> bytes:
    header = bytes([seq, 1, 1, module]) + command.to_bytes(2, "big") + b"\x00"
    return struct.pack(">H", len(header) + len(body)) + header + body



class RouterTests(unittest.IsolatedAsyncioTestCase):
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



if __name__ == "__main__":
    _ = unittest.main()
