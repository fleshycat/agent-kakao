"""Passive CLI event policy. No Bridge, UI actions, message history or persistent state."""
from collections import Counter, OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import signal
import sys
import threading
import time
from urllib.parse import urlsplit

from .errors import KakaoError

DEDUP_SECONDS, DEDUP_LIMIT = 15, 1024
WEBHOOK_PENDING, WEBHOOK_WAIT = 100, 3
_DIAGNOSTIC_LOCK = threading.Lock()
ERRORS = {
    "invalid_args": "use listen --source auto|x11|win32 [--duration positive-seconds] [--webhook URL] "
                    "[--preview --rooms aliases]",
    "unsupported_platform": "listen requires native Linux X11 or Windows Win32",
    "unsupported_source": "the selected event source requires its native operating system",
    "preview_unavailable": "preview requires the Win32 source and explicit allowlisted aliases",
    "room_not_allowed": "every preview alias must exist in the configured room allowlist with an exact title",
    "config_unavailable": "could not revalidate the preview allowlist",
    "webhook_refused": "use an HTTPS webhook URL, or HTTP only to loopback, without URL credentials",
    "webhook_failed": "webhook delivery failed, was dropped, or did not finish before shutdown",
    "stdout_failed": "could not write the event stream",
    "listen_failed": "the passive event source failed; check its availability and permissions",
    "display_unavailable": "X11 requires an available DISPLAY; Wayland-only sessions are unsupported",
    "x11_unavailable": "X11 observation is unavailable; check DISPLAY, X11 display access and native libX11 installation",
    "x11_connection_failed": "could not connect to DISPLAY; check X11 display access",
    "wayland_unsupported": "Wayland-only sessions are unsupported; use a native X11 session",
    "win32_unavailable": "could not initialize native Win32 event observation",
    "signal_process_scan_failed": "could not observe KakaoTalk process status; check native process access",
    "signal_hook_failed": "could not register passive Win32 window event hooks; check desktop access",
    "signal_pump_failed": "the native Win32 event loop failed; check desktop availability",
}


def _json(entry):
    return json.dumps(entry, ensure_ascii=False, separators=(",", ":"))


def _discard_failed_stdout(output):
    """Keep Python's final flush from producing a second error after a failed real stdout write."""
    if output is not sys.stdout:
        return
    try:
        descriptor = output.fileno()
        discard = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(discard, descriptor)
        finally:
            os.close(discard)
    except (OSError, ValueError, AttributeError):
        pass


def diagnostic(output, kind, **fields):
    """Only callers' fixed fields reach diagnostics, never raw backend or HTTP errors."""
    with _DIAGNOSTIC_LOCK:
        print(_json({"type": kind, **fields}), file=output, flush=True)


def _source(source):
    native = "win32" if sys.platform == "win32" else "x11" if sys.platform.startswith("linux") else None
    if source not in ("auto", "x11", "win32"):
        raise KakaoError("invalid_args")
    if source == "auto":
        if native is None:
            raise KakaoError("unsupported_platform")
        return native
    if source != native:
        raise KakaoError("unsupported_source")
    return source


def _backend(source):
    return importlib.import_module(".backends." + ("xsignals" if source == "x11" else "winsignals"), __package__)


def _aliases(rooms):
    if not isinstance(rooms, str):
        raise KakaoError("invalid_args")
    aliases = tuple(a.strip() for a in rooms.split(","))
    if not all(aliases) or len(set(aliases)) != len(aliases):
        raise KakaoError("invalid_args")
    return aliases


def _titles(config, aliases):
    """Read the current explicit allowlist. read_any and title-as-alias fallbacks never apply."""
    try:
        cfg = json.loads(Path(config).read_text("utf-8"))
        rooms = cfg["rooms"]
        if not isinstance(rooms, dict):
            raise ValueError
        titles = {}
        for alias in aliases:
            room = rooms.get(alias)
            title = room.get("title") if isinstance(room, dict) else None
            if not isinstance(title, str) or not title.strip():
                raise KakaoError("room_not_allowed")
            titles[alias] = title
        counts = Counter(room["title"] for room in rooms.values() if isinstance(room, dict)
                         and isinstance(room.get("title"), str))
        return {alias: title for alias, title in titles.items() if counts[title] == 1}
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        raise KakaoError("config_unavailable") from None


class Dedup:
    """Fixed-size, expiring hashes; raw backend keys and events are never retained."""

    def __init__(self):
        self.seen = OrderedDict()

    def duplicate(self, key, now):
        while self.seen and next(iter(self.seen.values())) <= now - DEDUP_SECONDS:
            self.seen.popitem(last=False)
        digest = hashlib.sha256(key.encode("utf-8", "surrogatepass")).digest()
        if digest in self.seen:
            return True
        self.seen[digest] = now
        if len(self.seen) > DEDUP_LIMIT:
            self.seen.popitem(last=False)
        return False


@contextmanager
def _signals():
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        if stopping:
            return
        stopping = True
        raise KeyboardInterrupt

    previous = {}
    try:
        for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
            number = getattr(signal, name, None)
            if number is not None:
                previous[number] = signal.signal(number, stop)
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def _check_webhook(url):
    from .stream import check_url
    try:
        parts = urlsplit(url)
        check_url(url)
        if parts.username is not None or parts.password is not None or parts.fragment or parts.netloc.endswith(":"):
            raise ValueError
        # Accessing port also rejects nonnumeric or out-of-range ports before any delivery.
        _ = parts.port
    except (KakaoError, TypeError, ValueError):
        raise KakaoError("webhook_refused") from None


def run(*, source="auto", duration=None, webhook=None, preview=False, rooms=None, config=None,
        stdout=None, stderr=None):
    """Run a bounded-memory NDJSON listener, returning its CLI exit status. No events are saved."""
    with _signals():
        return _run(source=source, duration=duration, webhook=webhook, preview=preview, rooms=rooms, config=config,
                    stdout=stdout, stderr=stderr)


def _run(*, source, duration, webhook, preview, rooms, config, stdout, stderr):
    stdout, stderr = sys.stdout if stdout is None else stdout, sys.stderr if stderr is None else stderr
    selected, iterator, publisher = None, None, None
    emitted = dropped = duplicates = 0
    exit_code, stopped, delivery = 0, "complete", None

    def error(code):
        diagnostic(stderr, "error", code=code, message=ERRORS[code])

    def webhook_log(entry):
        # stream.Webhook may report a URL, response details or an exception string. None are forwarded.
        error("webhook_failed")

    try:
        if duration is not None and (isinstance(duration, bool) or not isinstance(duration, (int, float))
                                     or not math.isfinite(duration) or duration <= 0):
            raise KakaoError("invalid_args")
        selected = _source(source)
        if preview:
            if selected != "win32" or rooms is None:
                raise KakaoError("preview_unavailable")
            aliases = _aliases(rooms)
            _titles(config, aliases)
        elif rooms is not None:
            raise KakaoError("invalid_args")
        if webhook is not None:
            _check_webhook(webhook)
        dedup = Dedup()
        last_running = None
        if webhook is not None:
            from .stream import Webhook
            try:
                publisher = Webhook(webhook, os.environ.get("AGENT_KAKAO_WEBHOOK_SECRET") or None,
                                    timeout=2, retries=1, backoff=0.25, pending=WEBHOOK_PENDING, log=webhook_log)
            except Exception:
                raise KakaoError("webhook_failed") from None
        deadline = None if duration is None else time.monotonic() + duration
        iterator = iter(_backend(selected).events(duration=duration, preview=preview))
        for event in iterator:
            now = time.monotonic()
            if deadline is not None and now >= deadline:
                stopped = "duration"
                break
            if not isinstance(event, dict):
                dropped += 1
                continue
            if event.get("kind") == "status":
                if isinstance(event.get("running"), bool):
                    running = event["running"]
                    diagnostic(stderr, "heartbeat" if running is last_running else "status",
                               source=selected, running=running)
                    last_running = running
                continue
            if event.get("kind") != "popup":
                dropped += 1
                continue
            key = event.get("key")
            if not isinstance(key, str) or not key:
                dropped += 1
                continue
            out = {"type": "popup", "source": selected,
                   "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "untrusted": True}
            if preview:
                # Recheck each emission, including webhook delivery, without using Bridge or a cached policy.
                titles = _titles(config, aliases)
                matches = [alias for alias, title in titles.items() if title == event.get("title")]
                text = event.get("text")
                if len(matches) != 1 or not isinstance(text, str) or not text.strip():
                    dropped += 1
                    continue
                out.update(type="preview", room=matches[0], text=text)
            if dedup.duplicate(key, now):
                duplicates += 1
                continue
            line = _json(out)
            try:
                print(line, file=stdout, flush=True)
            except OSError:
                _discard_failed_stdout(stdout)
                raise KakaoError("stdout_failed") from None
            emitted += 1
            if publisher is not None:
                try:
                    publisher.send(line)
                except Exception:
                    raise KakaoError("webhook_failed") from None
        else:
            if duration is not None:
                stopped = "duration"
    except KeyboardInterrupt:
        stopped = "signal"
    except KakaoError as exc:
        code = exc.code if isinstance(exc.code, str) and exc.code in ERRORS else "listen_failed"
        error(code)
        exit_code, stopped = (2 if code == "invalid_args" else 1), "error"
    except Exception:
        error("listen_failed")
        exit_code, stopped = 1, "error"
    finally:
        try:
            if iterator is not None and hasattr(iterator, "close"):
                iterator.close()
        except KeyboardInterrupt:
            stopped = "signal"
        except Exception:
            error("listen_failed")
            exit_code, stopped = 1, "error"
        try:
            if publisher is not None:
                result = publisher.close(wait=WEBHOOK_WAIT)
                counters = {key: result[key] for key in ("delivered", "failed", "dropped", "pending")}
                if any(type(value) is not int or value < 0 for value in counters.values()):
                    raise ValueError
                delivery = counters
                if any(delivery.get(k, 0) for k in ("failed", "dropped", "pending")):
                    error("webhook_failed")
                    exit_code = 1
        except KeyboardInterrupt:
            stopped = "signal"
            error("webhook_failed")
            exit_code = 1
        except Exception:
            error("webhook_failed")
            exit_code = 1
        diagnostic(stderr, "summary", source=selected, events=emitted, dropped=dropped, duplicates=duplicates,
                   stopped=stopped, ok=exit_code == 0, **({"webhook": delivery} if delivery is not None else {}))
    return exit_code
