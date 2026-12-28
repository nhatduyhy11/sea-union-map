"""Batch SEA crawler: chạy mọi account trong auth JSON, tuần tự hoặc song song (--jobs).

Mỗi key (email) trong ``<prefix>_allLoginList.value`` của auth JSON là một lượt
fresh-auth crawl qua ``tools/socket_log/sea_socket/crawler.py`` — cùng flow
``--auth-json PATH --acc EMAIL`` như chạy tay, chỉ khác gọi hàng loạt:

- Trước/sau mỗi lượt log key + duration; mỗi dòng stdout của crawler có prefix
  ``[email]`` để phân biệt các lượt khi cuộn log.
- Account lỗi validation (thiếu access_token, username lệch key…) SKIP trước
  khi mở browser — dùng lại rule chọn account của ``browser/auth.py``.
- Token hết hạn ghi EXPIRED và luôn sang lượt kế, kể cả với ``--fail-fast``.
- Acc chưa có guild ghi NO_GUILD, cũng luôn sang lượt kế.
- Crawl fail ghi FAIL rồi sang lượt kế, trừ khi ``--fail-fast`` (không mở lượt mới,
  các lượt đang chạy vẫn chạy nốt).
- Cuối chạy in bảng tổng kết + list acc cần lấy lại token + cảnh báo các acc cùng server (lượt ghi sau đè
  file ``<server>.json`` của lượt trước).

Usage:
    uv run python scripts/fullcrawl.py /path/to/auth.json
    uv run python scripts/fullcrawl.py /path/to/auth.json --dry-run
    uv run python scripts/fullcrawl.py /path/to/auth.json --headless --jobs 3
    uv run python scripts/fullcrawl.py /path/to/auth.json --headless \
        --dump-out src/data/snapshots/261116/

Auth JSON chỉ đọc, không bao giờ bị ghi lại; nên giữ ngoài repo hoặc trong
đường dẫn đã gitignore.
"""

import argparse
import json
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from typing import TextIO, cast

REPO_ROOT = Path(__file__).resolve().parents[1]
SOCKET_LOG_ROOT = REPO_ROOT / "tools" / "socket_log"
CRAWLER = SOCKET_LOG_ROOT / "sea_socket" / "crawler.py"

sys.path.insert(0, str(SOCKET_LOG_ROOT))
try:
    from browser import auth
    from browser.navigation import colorize
    from sea_socket.event_cache import event_start_for_day
    from sea_socket.report import SNAPSHOT_ROOT, event_day
except ImportError as exc:  # wrapper chạy bằng interpreter có playwright
    raise SystemExit(
        f"thiếu dependency crawler ({exc}) — chạy qua " +
        "'uv run python scripts/fullcrawl.py ...'"
    ) from None

SERVER_LINE = re.compile(r"\[meta\] logged-in server: (\S+)")
MATRIX_GREEN = "\033[38;5;46m"  # palette 256 màu #00ff00 — cùng kiểu với ORANGE
FAIL_RED = "\033[38;5;196m"
ANSI_COLOR = re.compile(r"\x1b\[[0-9;]*m")
LOG_DIR = REPO_ROOT / ".tmp"
_log_file: TextIO | None = None
_emit_lock = threading.Lock()
select_account = cast(Callable[[object, str], tuple[object, str]], auth.select_account)


def fmt_duration(seconds: float) -> str:
    return f"{int(seconds) // 60}m{int(seconds) % 60:02d}s"


def emit(line: str) -> None:
    """In ra console + append vào log file (bỏ ANSI để file sạch)."""
    with _emit_lock:
        print(line, flush=True)
        if _log_file is not None:
            _ = _log_file.write(ANSI_COLOR.sub("", line) + "\n")
            _log_file.flush()


def log(message: str) -> None:
    emit(f"[{time.strftime('%H:%M:%S')}] {message}")


def load_accounts(path: Path) -> tuple[object, list[str]]:
    """Trả về (source JSON, các email theo thứ tự trong file)."""
    try:
        source = cast(object, json.loads(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"[auth] không đọc được auth JSON ({exc})") from None
    if not isinstance(source, dict):
        raise SystemExit("[auth] auth JSON phải là object của các key localStorage")
    source = cast(dict[str, object], source)
    lists = [key for key in source if key.endswith("_allLoginList")]
    if len(lists) != 1:
        raise SystemExit(
            f"[auth] cần đúng 1 key *_allLoginList, tìm thấy {len(lists)}")
    login_list = source[lists[0]]
    accounts = cast(dict[str, object], login_list).get("value") if isinstance(
        login_list, dict) else None
    if not isinstance(accounts, dict) or not accounts:
        raise SystemExit("[auth] allLoginList.value rỗng hoặc sai cấu trúc")
    return source, list(cast(dict[str, object], accounts))


def crawl_one(email: str, auth_path: Path, dump_out: Path | None, *,
              headless: bool, timeout_min: float,
              event_start: str) -> tuple[str, str | None]:
    """Chạy 1 lượt crawler, stream stdout kèm prefix; trả (DONE|FAIL|EXPIRED|NO_GUILD, server)."""
    cmd = [sys.executable, str(CRAWLER),
           "--auth-json", str(auth_path), "--acc", email,
           "--event-start", event_start]
    if dump_out is None:
        cmd.append("--no-dump")
    else:
        cmd.extend(["--dump-out", str(dump_out)])
    if headless:
        cmd.append("--headless")
    started = time.monotonic()
    log(colorize(f"===== START acc: {email} =====", MATRIX_GREEN))
    server: str | None = None

    proc: subprocess.Popen[str] = subprocess.Popen(cmd, cwd=REPO_ROOT, text=True, encoding="utf-8",
                            errors="replace", stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, bufsize=1)
    # Watchdog chống crawl treo làm kẹt cả loạt: kill để dòng đọc thoát EOF.
    watchdog = (threading.Timer(timeout_min * 60, proc.kill)
                if timeout_min > 0 else None)
    if watchdog is not None:
        watchdog.daemon = True
        watchdog.start()
    assert proc.stdout is not None
    for line in cast(Iterable[str], proc.stdout):
        emit(f"  [{email}] {line.rstrip(chr(10))}")
        match = SERVER_LINE.search(line)
        if match and match.group(1) != "unknown":
            server = match.group(1)
    returncode = proc.wait()
    if watchdog is not None:
        watchdog.cancel()
    timed_out = returncode == -9  # SIGKILL từ watchdog
    elapsed = fmt_duration(time.monotonic() - started)
    if timed_out:
        log(colorize(f"===== FAIL  acc: {email} — quá {timeout_min:g} phút, " +
                     f"bị kill ({elapsed}) =====", FAIL_RED))
        return "FAIL", server
    if returncode == auth.TOKEN_EXPIRED_EXIT:
        log(colorize(f"===== EXPIRED acc: {email} — token hết hạn, skip ({elapsed}) =====",
                     FAIL_RED))
        return "EXPIRED", server
    if returncode == auth.NO_GUILD_EXIT:
        log(colorize(f"===== NO_GUILD acc: {email} — acc chưa có guild, skip ({elapsed}) =====",
                     FAIL_RED))
        return "NO_GUILD", server
    if returncode != 0:
        log(colorize(f"===== FAIL  acc: {email} — exit {returncode} ({elapsed}) =====",
                     FAIL_RED))
        return "FAIL", server
    dump = "cache only (không dump)"
    if dump_out is not None:
        dump = dump_out / f"{server}.json" if server and not dump_out.suffix else dump_out
    log(colorize(f"===== DONE  acc: {email} ({elapsed}, server {server or '?'}) → {dump} =====",
                 MATRIX_GREEN))
    return "DONE", server


class Arguments(argparse.Namespace):
    auth_json: Path = Path()
    dump_out: Path | None = None
    headless: bool = False
    event_start: str | None = None
    no_dump: bool = False
    only: str | None = None
    fail_fast: bool = False
    timeout_min: float = 0
    jobs: int = 1
    dry_run: bool = False


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    _ = parser.add_argument("auth_json", type=Path,
                        help="File JSON localStorage SDK (chỉ đọc)")
    _ = parser.add_argument("--dump-out", type=Path, default=None,
                        help="Thư mục/file đích cho từng lượt crawl (mặc định " +
                             "src/data/snapshots/<event-day>/)")
    _ = parser.add_argument("--headless", action="store_true",
                        help="Chạy crawler không mở cửa sổ browser")
    _ = parser.add_argument("--event-start", default=None,
                        help="Ngày đầu đợt YYMMDD; dùng khi crawl cache trước đợt")
    _ = parser.add_argument("--no-dump", action="store_true",
                        help="Chỉ crawl và tạo/dùng cache, không xuất snapshot")
    _ = parser.add_argument("--only", default=None,
                        help="Chỉ crawl các email này, phân tách bằng phẩy")
    _ = parser.add_argument("--fail-fast", action="store_true",
                        help="Dừng cả loạt ở lượt FAIL đầu tiên")
    _ = parser.add_argument("--timeout-min", type=float, default=0,
                        help="Giới hạn phút mỗi lượt (0 = không giới hạn); " +
                             "quá hạn thì kill và ghi FAIL")
    _ = parser.add_argument("--jobs", type=int, default=1,
                        help="Số acc crawl song song (mặc định 1); mỗi acc mở 1 browser")
    _ = parser.add_argument("--dry-run", action="store_true",
                        help="List account + validation, không crawl")
    args = parser.parse_args(namespace=Arguments())
    if args.jobs < 1:
        parser.error("--jobs phải >= 1")
    if args.no_dump and args.dump_out is not None:
        parser.error("--no-dump không dùng cùng --dump-out")
    try:
        if args.event_start is None:
            args.event_start = event_start_for_day(event_day())
        elif (not re.fullmatch(r"\d{6}", args.event_start)
              or datetime.strptime(args.event_start, "%y%m%d").strftime("%y%m%d")
              != args.event_start):
            raise ValueError("--event-start phải là ngày hợp lệ dạng YYMMDD")
    except ValueError as exc:
        parser.error(str(exc))

    auth_path = args.auth_json.resolve()
    source, emails = load_accounts(auth_path)
    if args.only:
        wanted = [item.strip() for item in args.only.split(",") if item.strip()]
        unknown = [email for email in wanted if email not in emails]
        if unknown:
            parser.error(f"--only chứa email không có trong auth JSON: {unknown}")
        emails = wanted

    # Validate trước bằng đúng rule của crawler (select_account tự deepcopy,
    # không đụng source), bỏ acc hỏng khỏi lượt chạy.
    runnable: list[str] = []
    skipped: list[tuple[str, str]] = []
    for email in emails:
        try:
            _ = select_account(source, email)
            runnable.append(email)
        except (ValueError, TypeError) as exc:
            skipped.append((email, str(exc)))

    dump_out = (None if args.no_dump else
                args.dump_out.resolve() if args.dump_out is not None
                else SNAPSHOT_ROOT / event_day())
    log(f"auth: {auth_path}")
    log(f"accounts: {len(emails)} ({len(runnable)} chạy, {len(skipped)} skip)")
    for email, reason in skipped:
        log(f"  SKIP {email}: {reason}")
    log(f"event-start: {args.event_start}")
    if dump_out is None:
        log("no-dump: chỉ crawl và tạo/dùng cache.")
    else:
        log(f"dump-out: {dump_out} ({'file cố định — lượt sau đè lượt trước!' if dump_out.suffix else 'mỗi server một <server>.json'})")
    if args.dry_run:
        for email in runnable:
            log(f"  RUN  {email}")
        log("dry-run: không crawl.")
        return

    results: list[tuple[str, str, str | None]] = []  # email, status, server
    global _log_file
    LOG_DIR.mkdir(exist_ok=True)
    log_path = LOG_DIR / f"fullcrawl.{time.strftime('%y%m%d_%H%M%S')}.log"
    with open(log_path, "w", encoding="utf-8") as log_file:
        _log_file = log_file
        try:
            log(f"log: {log_path}")
            queue = list(enumerate(runnable, start=1))
            running: dict[Future[tuple[str, str | None]], str] = {}
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                while queue or running:
                    while queue and len(running) < args.jobs:
                        index, email = queue.pop(0)
                        log(f"— lượt {index}/{len(runnable)} —")
                        running[pool.submit(crawl_one, email, auth_path, dump_out,
                                            headless=args.headless,
                                            timeout_min=args.timeout_min,
                                            event_start=args.event_start)] = email
                    # Timeout để Ctrl+C không bị kẹt trong lock trên Windows.
                    done, _pending = wait(running, timeout=0.5,
                                          return_when=FIRST_COMPLETED)
                    for future in done:
                        status, server = future.result()
                        results.append((running.pop(future), status, server))
                        if status == "FAIL" and args.fail_fast and queue:
                            log("fail-fast: dừng cả loạt.")
                            queue.clear()
            results.sort(key=lambda row: runnable.index(row[0]))

            # Tổng kết gọn: trạng thái + server mỗi acc (thời lượng từng lượt ở log trên).
            log("===== TỔNG KẾT =====")
            width = max([len(row[0]) for row in results] + [len("email")]) if results else len("email")
            for email, status, server in results:
                log(f"  {email:<{width}}  {status}  server={server or '?'}")
            done_servers = [server for _, status, server in results
                            if status == "DONE" and server]
            if dump_out is not None:
                for server in {s for s in done_servers if done_servers.count(s) > 1}:
                    log(f"  WARN server {server}: nhiều acc cùng cụm — file dump bị lượt sau ghi đè.")
            expired = [email for email, status, _ in results if status == "EXPIRED"]
            if expired:
                log(f"{len(expired)}/{len(results)} acc hết hạn token — đăng nhập lại, " +
                    f"cập nhật auth JSON rồi chạy: --only '{','.join(expired)}'")
            no_guild = [email for email, status, _ in results if status == "NO_GUILD"]
            if no_guild:
                log(f"{len(no_guild)}/{len(results)} acc chưa có guild — vào guild " +
                    f"rồi chạy: --only '{','.join(no_guild)}'")
            failed = sum(1 for _, status, _ in results if status == "FAIL")
            if failed:
                log(f"{failed}/{len(results)} lượt FAIL — xem log từng lượt ở trên.")
            if failed or expired or no_guild:
                sys.exit(1)
        finally:
            _log_file = None


if __name__ == "__main__":
    main()
