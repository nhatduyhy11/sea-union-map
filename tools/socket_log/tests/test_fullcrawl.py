"""Batch event selection and cache-only subprocess contract, without login."""

import sys
import tempfile
import threading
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
            ), ("DONE", "153"))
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

    def test_expired_token_continues_and_is_reported(self):
        emails = ["a@example.com", "b@example.com"]
        procs = [Mock(stdout=[], wait=Mock(return_value=fullcrawl.auth.TOKEN_EXPIRED_EXIT)),
                 Mock(stdout=[], wait=Mock(return_value=0))]
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(sys, "argv", ["fullcrawl", "auth.json", "--no-dump",
                                           "--fail-fast", "--event-start", "261207"]), \
                patch.object(fullcrawl, "LOG_DIR", Path(tmp)), \
                patch.object(fullcrawl, "load_accounts", return_value=({}, emails)), \
                patch.object(fullcrawl, "select_account"), \
                patch("subprocess.Popen", side_effect=procs) as popen, \
                patch.object(fullcrawl, "log") as log, \
                self.assertRaises(SystemExit) as exc:
            fullcrawl.main()
        self.assertEqual(exc.exception.code, 1)
        self.assertEqual(popen.call_count, 2)
        lines = [call.args[0] for call in log.call_args_list]
        self.assertTrue(any("1/2 acc hết hạn" in line and "--only 'a@example.com'" in line
                            for line in lines))

    def test_no_guild_continues_and_is_reported(self):
        emails = ["a@example.com", "b@example.com"]
        procs = [Mock(stdout=[], wait=Mock(return_value=fullcrawl.auth.NO_GUILD_EXIT)),
                 Mock(stdout=[], wait=Mock(return_value=0))]
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(sys, "argv", ["fullcrawl", "auth.json", "--no-dump",
                                           "--fail-fast", "--event-start", "261207"]), \
                patch.object(fullcrawl, "LOG_DIR", Path(tmp)), \
                patch.object(fullcrawl, "load_accounts", return_value=({}, emails)), \
                patch.object(fullcrawl, "select_account"), \
                patch("subprocess.Popen", side_effect=procs) as popen, \
                patch.object(fullcrawl, "log") as log, \
                self.assertRaises(SystemExit) as exc:
            fullcrawl.main()
        self.assertEqual(exc.exception.code, 1)
        self.assertEqual(popen.call_count, 2)
        lines = [call.args[0] for call in log.call_args_list]
        self.assertTrue(any("1/2 acc chưa có guild" in line and "--only 'a@example.com'" in line
                            for line in lines))

    def run_batch(self, emails: list[str], crawl_one: object, *extra: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(sys, "argv", ["fullcrawl", "auth.json", "--no-dump",
                                           "--event-start", "261207", *extra]), \
                patch.object(fullcrawl, "LOG_DIR", Path(tmp)), \
                patch.object(fullcrawl, "load_accounts", return_value=({}, emails)), \
                patch.object(fullcrawl, "select_account"), \
                patch.object(fullcrawl, "crawl_one", crawl_one), \
                patch.object(fullcrawl, "log") as log:
            try:
                fullcrawl.main()
            except SystemExit as exc:
                self.assertEqual(exc.code, 1)
        return [call.args[0] for call in log.call_args_list]

    def test_jobs_overlap_and_summary_keeps_account_order(self):
        both_running = threading.Barrier(2, timeout=5)
        b_finished = threading.Event()

        def crawl_one(email: str, *_args: object, **_kwargs: object) -> tuple[str, str]:
            _ = both_running.wait()  # breaks unless two accounts run at once
            if email == "a@example.com":
                self.assertTrue(b_finished.wait(5))
            else:
                b_finished.set()
            return "DONE", email[0]

        lines = self.run_batch(["a@example.com", "b@example.com"], crawl_one, "--jobs", "2")
        rows = [line.split()[0] for line in lines if "server=" in line]
        self.assertEqual(rows, ["a@example.com", "b@example.com"])

    def test_fail_fast_starts_no_further_account(self):
        crawl_one = Mock(return_value=("FAIL", None))
        _ = self.run_batch(["a@example.com", "b@example.com"], crawl_one, "--fail-fast")
        self.assertEqual(crawl_one.call_count, 1)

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
