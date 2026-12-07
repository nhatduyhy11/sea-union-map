"""Batch event selection and cache-only subprocess contract, without login."""

import sys
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import fullcrawl


class FullcrawlTests(unittest.TestCase):
    def test_cache_only_passes_event_and_disables_dump(self):
        proc = Mock(stdout=["[meta] logged-in server: 153\n"], wait=Mock(return_value=0))
        with patch("subprocess.Popen", return_value=proc) as popen, \
                patch.object(fullcrawl, "log"):
            self.assertEqual(fullcrawl.crawl_one(
                "a@example.com", Path("auth.json"), None,
                headless=True, timeout_min=0, event_start="261207",
            ), (True, "153"))
        cmd = cast(list[str], popen.call_args.args[0])
        self.assertEqual(cmd[cmd.index("--event-start") + 1], "261207")
        self.assertIn("--no-dump", cmd)
        self.assertNotIn("--dump-out", cmd)

    def test_snapshot_passes_output_and_event(self):
        proc = Mock(stdout=[], wait=Mock(return_value=0))
        with patch("subprocess.Popen", return_value=proc) as popen, \
                patch.object(fullcrawl, "log"):
            _ = fullcrawl.crawl_one(
                "a@example.com", Path("auth.json"), Path("snapshots/261207"),
                headless=False, timeout_min=0, event_start="261207",
            )
        cmd = cast(list[str], popen.call_args.args[0])
        self.assertEqual(cmd[cmd.index("--dump-out") + 1], "snapshots/261207")
        self.assertNotIn("--no-dump", cmd)

    def test_default_event_uses_calendar_during_round(self):
        with patch.object(sys, "argv", ["fullcrawl", "auth.json", "--dry-run"]), \
                patch.object(fullcrawl, "event_day", return_value="261207"), \
                patch.object(fullcrawl, "load_accounts", return_value=({}, [])), \
                patch.object(fullcrawl, "log") as log:
            fullcrawl.main()
        log.assert_any_call("event-start: 261207")

    def test_missing_event_stops_before_accounts_or_subprocesses(self):
        with patch.object(sys, "argv", ["fullcrawl", "auth.json"]), \
                patch.object(fullcrawl, "event_day", return_value="261204"), \
                patch.object(fullcrawl, "load_accounts") as load, \
                patch("subprocess.Popen") as popen, \
                patch("sys.stderr"), self.assertRaises(SystemExit) as exc:
            fullcrawl.main()
        self.assertEqual(exc.exception.code, 2)
        load.assert_not_called()
        popen.assert_not_called()

    def test_pre_event_override_and_invalid_arguments(self):
        base = ["fullcrawl", "auth.json", "--dry-run", "--no-dump"]
        with patch.object(sys, "argv", base + ["--event-start", "261207"]), \
                patch.object(fullcrawl, "load_accounts", return_value=({}, [])), \
                patch.object(fullcrawl, "log") as log:
            fullcrawl.main()
        log.assert_any_call("event-start: 261207")
        for extra in (["--event-start", "261232"],
                      ["--event-start", "261207", "--dump-out", "snapshots"]):
            with self.subTest(extra=extra), patch.object(sys, "argv", base + extra), \
                    patch("sys.stderr"), self.assertRaises(SystemExit) as exc:
                fullcrawl.main()
            self.assertEqual(exc.exception.code, 2)
