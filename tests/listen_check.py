"""Standalone no-login listener checks: PYTHONPATH=. python tests/listen_check.py.

All event sources are synthetic. HTTP binds only to loopback; no UI, KakaoTalk or Wine is accessed.
"""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime
import hashlib
import hmac
import http.server
import io
import json
import os
from pathlib import Path
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent_kakao import cli, listen, stream
from agent_kakao.errors import KakaoError


SECRET = "synthetic-private-marker"


def popup(key="opaque", **extra):
    return {"kind": "popup", "key": key, "width": 400, "height": 200, **extra}


def lines(value):
    return [json.loads(line) for line in value.splitlines()]


@contextmanager
def source(events, platform="linux"):
    calls, closed = [], []
    native_source = listen._source

    def select(value):
        # Spoof only source selection: SSL and other stdlib code must see the real host platform.
        with patch.object(sys, "platform", platform):
            return native_source(value)

    def generate(**kwargs):
        calls.append(kwargs)
        try:
            yield from events() if callable(events) else events
        finally:
            closed.append(True)

    with patch.object(listen, "_source", side_effect=select), \
            patch.object(listen, "_backend", return_value=SimpleNamespace(events=generate)):
        yield calls, closed


def run(**kwargs):
    out, err = io.StringIO(), io.StringIO()
    rc = listen.run(stdout=out, stderr=err, **kwargs)
    return rc, lines(out.getvalue()), lines(err.getvalue())


class Receiver(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.received.append((dict(self.headers), body))
        self.send_response(self.server.response_status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):
        # Avoid reverse DNS; this fixture never resolves a hostname or binds to an external interface.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


@contextmanager
def receiver(status=200):
    with Server(("127.0.0.1", 0), Receiver) as server:
        server.received, server.response_status = [], status
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server, f"http://127.0.0.1:{server.server_address[1]}/{SECRET}?token={SECRET}"
        finally:
            server.shutdown()
            thread.join(2)


@contextmanager
def configuration(rooms, **extra):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "config.json"
        path.write_text(json.dumps({"rooms": rooms, **extra}), encoding="utf-8")
        yield path


class ListenChecks(unittest.TestCase):
    def test_signal_schema_privacy_status_heartbeat_and_no_disk_or_default_delivery(self):
        events = [{"kind": "status", "running": False, "title": SECRET},
                  {"kind": "status", "running": False}, {"kind": "status", "running": True},
                  popup(SECRET, title=SECRET, text=SECRET, pid=123, window=SECRET), popup(SECRET)]
        with source(events) as (calls, closed), patch.object(Path, "read_text", side_effect=AssertionError("read disk")), \
                patch.object(stream, "Webhook", side_effect=AssertionError("default delivery")), \
                patch.dict(os.environ, {"AGENT_KAKAO_WEBHOOK_SECRET": SECRET}):
            rc, out, err = run(config=Path(SECRET))
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [{"duration": None, "preview": False}])
        self.assertEqual(closed, [True])
        self.assertEqual(set(out[0]), {"type", "source", "timestamp", "untrusted"})
        self.assertEqual((out[0]["type"], out[0]["source"], out[0]["untrusted"]), ("popup", "x11", True))
        self.assertIsNotNone(datetime.fromisoformat(out[0]["timestamp"]).utcoffset())
        self.assertEqual([e["type"] for e in err], ["status", "heartbeat", "status", "summary"])
        self.assertEqual((err[-1]["events"], err[-1]["duplicates"]), (1, 1))
        self.assertNotIn(SECRET, json.dumps([out, err]))

    def test_duration_and_explicit_source_forwarded_without_bridge(self):
        with source([{"kind": "status", "running": False}, popup()]) as (calls, _):
            rc, out, err = run(source="x11", duration=0.25)
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [{"duration": 0.25, "preview": False}])
        self.assertEqual(err[-1]["stopped"], "duration")
        self.assertEqual(len(out), 1)

    def test_native_sources_and_unsupported_platforms(self):
        for platform, expected in (("linux", "x11"), ("win32", "win32"), ("darwin", None)):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                if expected:
                    self.assertEqual(listen._source("auto"), expected)
                    self.assertEqual(listen._source(expected), expected)
                    other = "win32" if expected == "x11" else "x11"
                    rc, _, err = run(source=other)
                    self.assertEqual((rc, err[0]["code"]), (1, "unsupported_source"))
                else:
                    rc, _, err = run()
                    self.assertEqual((rc, err[0]["code"]), (1, "unsupported_platform"))

    def test_invalid_arguments_do_not_open_a_source_or_deliver(self):
        cases = [{"duration": n} for n in (0, -1, float("inf"), float("nan"), True, "3")]
        cases += [{"rooms": "a"}, {"source": SECRET}, {"preview": True},
                  {"preview": True, "rooms": "a,a"}, {"preview": True, "rooms": "a,,b"},
                  {"preview": True, "rooms": ""}]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), source([], "win32") as (calls, _), \
                    patch.object(stream, "Webhook", side_effect=AssertionError("unexpected delivery")):
                rc, out, err = run(**kwargs)
                self.assertIn(rc, (1, 2))
                self.assertEqual((out, calls), ([], []))
                self.assertNotIn(SECRET, json.dumps(err))

    def test_preview_refused_on_x11(self):
        with source([]) as (calls, _):
            rc, out, err = run(preview=True, rooms="a")
        self.assertEqual((rc, out, calls), (1, [], []))
        self.assertEqual(err[0]["code"], "preview_unavailable")

    def test_preview_requires_explicit_existing_aliases_ignores_read_any(self):
        for room_map in ({}, {"a": {"title": ""}}, {"a": SECRET}, {"a": {"title": 123}}):
            with configuration(room_map, read_any=True) as config, source([], "win32") as (calls, _):
                rc, out, err = run(preview=True, rooms="a", config=config)
            self.assertEqual((rc, out, calls), (1, [], []))
            self.assertEqual(err[0]["code"], "room_not_allowed")
        with configuration({"a": {"title": SECRET}}, read_any=True) as config, source([], "win32"):
            rc, out, err = run(preview=True, rooms=SECRET, config=config)
        self.assertEqual((rc, out), (1, []))
        self.assertNotIn(SECRET, json.dumps(err))

    def test_preview_exact_match_only_and_no_unmatched_fallback(self):
        events = [popup("a", title=SECRET, text="합성 미리보기\n둘째 줄", metadata=SECRET),
                  popup("b", title=SECRET + " ", text="drop"), popup("c", title="other", text="drop"),
                  popup("d", text="drop"), popup("e", title=SECRET), popup("f", title=SECRET, text=""),
                  popup("g", title=SECRET, text=123), popup("h", title=SECRET, text="   ")]
        with configuration({"a": {"title": SECRET}, "b": {"title": "other"}}, read_any=True) as config, \
                source(events, "win32"):
            rc, out, err = run(preview=True, rooms="a", config=config)
        self.assertEqual(rc, 0)
        self.assertEqual(len(out), 1)
        self.assertEqual(set(out[0]), {"type", "source", "timestamp", "untrusted", "room", "text"})
        self.assertEqual((out[0]["type"], out[0]["room"], out[0]["text"]), ("preview", "a", "합성 미리보기\n둘째 줄"))
        self.assertEqual(err[-1]["dropped"], 7)
        self.assertNotIn(SECRET, json.dumps([out, err]))

    def test_duplicate_configured_titles_drop_even_one_selected_alias(self):
        room_map = {"a": {"title": SECRET}, "b": {"title": SECRET}}
        for aliases in ("a", "a,b"):
            with configuration(room_map) as config, source([popup(title=SECRET, text=SECRET)], "win32"):
                rc, out, err = run(preview=True, rooms=aliases, config=config)
            self.assertEqual((rc, out, err[-1]["dropped"]), (0, [], 1))
            self.assertNotIn(SECRET, json.dumps(err))

    def test_preview_rechecks_changed_removed_or_corrupt_configuration(self):
        for change in ("changed", "removed", "corrupt", "duplicate"):
            with self.subTest(change=change), configuration({"a": {"title": SECRET}}) as config:
                def events():
                    yield popup("1", title=SECRET, text="first")
                    data = {"rooms": {"a": {"title": "changed"}}} if change == "changed" else {"rooms": {}}
                    if change == "duplicate":
                        data = {"rooms": {"a": {"title": SECRET}, "b": {"title": SECRET}}}
                    config.write_text("broken " + SECRET if change == "corrupt" else json.dumps(data), encoding="utf-8")
                    yield popup("2", title=SECRET, text="must drop")
                with source(events, "win32"):
                    rc, out, err = run(preview=True, rooms="a", config=config)
            self.assertEqual([e["text"] for e in out], ["first"])
            self.assertEqual(rc, 1 if change in ("removed", "corrupt") else 0)
            self.assertNotIn(SECRET, json.dumps(err))

    def test_dedup_expires_and_evicts_with_fixed_storage(self):
        cache = listen.Dedup()
        self.assertFalse(cache.duplicate(SECRET, 0))
        self.assertTrue(cache.duplicate(SECRET, 1))
        self.assertFalse(cache.duplicate(SECRET, listen.DEDUP_SECONDS))
        for index in range(listen.DEDUP_LIMIT * 5):
            self.assertFalse(cache.duplicate(str(index), listen.DEDUP_SECONDS))
        self.assertEqual(len(cache.seen), listen.DEDUP_LIMIT)
        self.assertTrue(all(type(key) is bytes and len(key) == 32 for key in cache.seen))
        self.assertNotIn(SECRET, repr(cache.seen))

    def test_malformed_events_drop_without_metadata_in_diagnostics(self):
        events = [None, SECRET, {"kind": SECRET}, popup(""), popup(None), {"kind": "status", "running": SECRET}]
        with source(events):
            rc, out, err = run()
        self.assertEqual((rc, out, err[-1]["dropped"]), (0, [], 5))
        self.assertNotIn(SECRET, json.dumps(err))

    def test_known_backend_codes_preserved_and_exception_details_redacted(self):
        codes = ("x11_unavailable", "display_unavailable", "signal_process_scan_failed", "signal_hook_failed",
                 "signal_pump_failed", SECRET)
        for code in codes:
            def events():
                raise KakaoError(code, SECRET)
                yield
            with source(events) as (_, closed):
                rc, out, err = run()
            self.assertEqual((rc, out, closed), (1, [], [True]))
            self.assertEqual(err[0]["code"], "listen_failed" if code == SECRET else code)
            self.assertNotIn(SECRET, json.dumps(err))
        self.assertIn("DISPLAY", listen.ERRORS["x11_unavailable"])
        self.assertIn("libX11", listen.ERRORS["x11_unavailable"])

    def test_unexpected_backend_failure_and_cleanup_failure_exit_nonzero(self):
        def events():
            try:
                yield popup()
                raise RuntimeError(SECRET)
            finally:
                raise RuntimeError(SECRET)
        with source(events):
            rc, out, err = run()
        self.assertEqual((rc, len(out)), (1, 1))
        self.assertEqual(err[-1]["stopped"], "error")
        self.assertNotIn(SECRET, json.dumps(err))

    def test_short_deadline_stops_and_closes_a_yielding_backend(self):
        with source([popup("before"), popup("after")]) as (_, closed), \
                patch.object(listen.time, "monotonic", side_effect=[0.0, 0.2, 1.1]):
            rc, out, err = run(duration=1)
        self.assertEqual((rc, len(out), closed), (0, 1, [True]))
        self.assertEqual(err[-1]["stopped"], "duration")

    def test_signals_restore_handlers_close_generator_and_exit_cleanly(self):
        for number in (signal.SIGINT, signal.SIGTERM):
            previous = signal.getsignal(number)
            def events():
                yield {"kind": "status", "running": False}
                signal.raise_signal(number)
                yield popup()
            with source(events) as (_, closed):
                rc, out, err = run()
            self.assertEqual((rc, out, closed), (0, [], [True]))
            self.assertEqual(err[-1]["stopped"], "signal")
            self.assertEqual(signal.getsignal(number), previous)

    def test_stdout_failure_never_leaks_data_or_queues_a_delivery(self):
        class Broken(io.StringIO):
            def write(self, value):
                raise BrokenPipeError(SECRET)
        err = io.StringIO()
        with source([popup(title=SECRET, text=SECRET)]):
            rc = listen.run(stdout=Broken(), stderr=err)
        self.assertEqual(rc, 1)
        self.assertEqual(lines(err.getvalue())[0]["code"], "stdout_failed")
        self.assertNotIn(SECRET, err.getvalue())

    def test_webhook_validation_happens_before_source_or_delivery(self):
        bad = ("http://example.invalid/" + SECRET, "ftp://127.0.0.1/" + SECRET,
               "https://" + SECRET + ":password@example.invalid/", "http://127.0.0.1:bad/" + SECRET,
               "http://127.0.0.1:99999/" + SECRET, "http://127.0.0.1/#" + SECRET, "")
        for url in bad:
            with self.subTest(url=url), source([]) as (calls, _), \
                    patch.object(stream, "Webhook", side_effect=AssertionError("unexpected delivery")):
                rc, out, err = run(webhook=url)
            self.assertEqual((rc, out, calls), (1, [], []))
            self.assertEqual(err[0]["code"], "webhook_refused")
            self.assertNotIn(SECRET, json.dumps(err))

    def test_loopback_webhook_is_signed_and_signal_payload_is_sanitized(self):
        with receiver() as (server, url), source([popup(SECRET, title=SECRET, text=SECRET)]), \
                patch.dict(os.environ, {"AGENT_KAKAO_WEBHOOK_SECRET": SECRET}):
            rc, out, err = run(webhook=url)
            got = server.received[:]
        self.assertEqual((rc, len(got)), (0, 1))
        headers, body = got[0]
        self.assertEqual(json.loads(body), out[0])
        expected = hmac.new(SECRET.encode(), headers["X-Agent-Kakao-Timestamp"].encode() + b"." + body,
                            hashlib.sha256).hexdigest()
        self.assertTrue(hmac.compare_digest(headers["X-Agent-Kakao-Signature"], "sha256=" + expected))
        self.assertNotIn(SECRET, body.decode())
        self.assertNotIn(SECRET, json.dumps(err))
        self.assertEqual(err[-1]["webhook"], {"delivered": 1, "failed": 0, "dropped": 0, "pending": 0})

    def test_loopback_webhook_gets_only_explicit_exact_preview_matches(self):
        events = [popup("1", title=SECRET, text="합성 알림"), popup("2", title="unmatched", text=SECRET),
                  popup("3", title=SECRET), popup("4", text=SECRET)]
        with receiver() as (server, url), configuration({"a": {"title": SECRET}}, read_any=True) as config, \
                source(events, "win32"):
            rc, out, err = run(preview=True, rooms="a", config=config, webhook=url)
            got = server.received[:]
        self.assertEqual((rc, len(out), len(got)), (0, 1, 1))
        self.assertEqual(json.loads(got[0][1]), out[0])
        self.assertEqual(out[0]["text"], "합성 알림")
        self.assertEqual(err[-1]["dropped"], 3)
        self.assertNotIn(SECRET, json.dumps([out, err]))

    def test_failed_webhook_is_bounded_redacted_and_exits_nonzero(self):
        with receiver(503) as (server, url), source([popup()]):
            rc, _, err = run(webhook=url)
            self.assertEqual(len(server.received), 2)
        self.assertEqual(rc, 1)
        self.assertEqual(err[-1]["webhook"]["failed"], 1)
        self.assertTrue(any(e.get("code") == "webhook_failed" for e in err))
        self.assertNotIn(SECRET, json.dumps(err))

    def test_webhook_policy_is_bounded_and_all_diagnostics_are_whitelisted(self):
        seen = {}

        class Publisher:
            def __init__(self, url, secret, **kwargs):
                seen.update(secret=secret, **kwargs)

            def send(self, line):
                seen["line"] = json.loads(line)
                seen["log"]({"error": SECRET, "room": SECRET, "url": SECRET})

            def close(self, wait):
                seen["wait"] = wait
                return {"delivered": 0, "failed": 1, "dropped": 2, "pending": 3, "error": SECRET}

        with source([popup(title=SECRET, text=SECRET)]), patch.object(stream, "Webhook", Publisher), \
                patch.dict(os.environ, {"AGENT_KAKAO_WEBHOOK_SECRET": SECRET}):
            rc, out, err = run(webhook="http://127.0.0.1/fixture")
        self.assertEqual(rc, 1)
        self.assertEqual(seen["secret"], SECRET)
        self.assertEqual((seen["timeout"], seen["retries"], seen["pending"], seen["wait"]), (2, 1, 100, 3))
        self.assertEqual(seen["line"], out[0])
        self.assertEqual(set(err[-1]["webhook"]), {"delivered", "failed", "dropped", "pending"})
        self.assertNotIn(SECRET, json.dumps([out, err]))

    def test_webhook_constructor_send_and_invalid_summary_failures_are_redacted(self):
        for failure in ("constructor", "send", "close", "summary"):
            class Publisher:
                def __init__(self, *args, **kwargs):
                    if failure == "constructor":
                        raise RuntimeError(SECRET)

                def send(self, line):
                    if failure == "send":
                        raise RuntimeError(SECRET)

                def close(self, wait):
                    if failure == "close":
                        raise RuntimeError(SECRET)
                    return {"delivered": SECRET if failure == "summary" else 0, "failed": 0, "dropped": 0, "pending": 0}

            with self.subTest(failure=failure), source([popup()]), patch.object(stream, "Webhook", Publisher):
                rc, _, err = run(webhook="http://127.0.0.1/fixture")
            self.assertEqual(rc, 1)
            self.assertEqual(err[0]["code"], "webhook_failed")
            self.assertNotIn(SECRET, json.dumps(err))

    def test_cli_listen_bypasses_bridge_and_has_no_mcp_tool(self):
        out_bytes, err_bytes = io.BytesIO(), io.BytesIO()
        out = io.TextIOWrapper(out_bytes, encoding="ascii")
        err = io.TextIOWrapper(err_bytes, encoding="ascii")
        with source([popup(text=SECRET)]), redirect_stdout(out), redirect_stderr(err), \
                patch.object(cli, "Bridge", side_effect=AssertionError("Bridge constructed")):
            with self.assertRaises(SystemExit) as exited:
                cli.main(["listen", "--duration", "0.5"])
        self.assertEqual(exited.exception.code, 0)
        self.assertEqual(lines(out_bytes.getvalue().decode())[0]["type"], "popup")
        self.assertEqual(lines(err_bytes.getvalue().decode())[-1]["type"], "summary")
        self.assertNotIn("listen", cli.COMMANDS)
        self.assertFalse(any("listen" in names for names in cli.PROFILES.values()))

    def test_cli_parse_failures_are_redacted_stderr_json(self):
        cases = [["--source", SECRET], ["--duration", SECRET], ["--webhook"], ["--unknown", SECRET],
                 ["--preview", "--rooms", "a", SECRET]]
        for argv in cases:
            with self.subTest(argv=argv), redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as exited:
                    cli.parser().parse_args(["listen", *argv])
            self.assertEqual((exited.exception.code, out.getvalue()), (2, ""))
            self.assertEqual(lines(err.getvalue())[0]["code"], "invalid_args")
            self.assertNotIn(SECRET, err.getvalue())

    def test_cli_preview_writes_utf8_single_line_events(self):
        out_bytes, err_bytes = io.BytesIO(), io.BytesIO()
        out = io.TextIOWrapper(out_bytes, encoding="ascii")
        err = io.TextIOWrapper(err_bytes, encoding="ascii")
        with configuration({"a": {"title": SECRET}}) as config, source([popup(title=SECRET, text="합성\n미리보기")], "win32"), \
                patch.object(cli, "CONFIG", config), redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as exited:
                cli.main(["listen", "--preview", "--rooms", "a"])
        self.assertEqual(exited.exception.code, 0)
        self.assertIn("합성".encode("utf-8"), out_bytes.getvalue())
        self.assertEqual(len(out_bytes.getvalue().splitlines()), 1)
        self.assertEqual(lines(out_bytes.getvalue().decode("utf-8"))[0]["text"], "합성\n미리보기")

    def test_subprocess_cli_rejects_nonfinite_duration_without_stdout_or_disk(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            env = {**os.environ, "AGENT_KAKAO_HOME": str(Path(folder) / "absent"), "PYTHONPATH": str(root)}
            result = subprocess.run([sys.executable, "-m", "agent_kakao.cli", "listen", "--duration", "nan"],
                                    cwd=root, env=env, capture_output=True, timeout=5)
            self.assertFalse(Path(folder, "absent").exists())
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertEqual([e["type"] for e in lines(result.stderr.decode("utf-8"))], ["error", "summary"])

    def test_subprocess_closed_stdout_has_a_clean_failure_exit(self):
        script = (
            "import sys\nsys.stdin.buffer.read(1)\n"
            "from types import SimpleNamespace\nfrom agent_kakao import cli, listen\n"
            "listen._backend = lambda source: SimpleNamespace(events=lambda **kw: "
            "iter([{'kind':'popup','key':'synthetic','width':1,'height':1}]))\n"
            "cli.main(['listen'])\n"
        )
        root = Path(__file__).resolve().parents[1]
        with patch.dict(os.environ, {"PYTHONPATH": str(root)}), \
                subprocess.Popen([sys.executable, "-c", script], cwd=root, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            process.stdout.close()
            process.stdout = None
            _, error = process.communicate(input=b"x", timeout=5)
        self.assertEqual(process.returncode, 1)
        self.assertEqual([e["type"] for e in lines(error.decode("utf-8"))], ["error", "summary"])
        self.assertNotIn(b"Traceback", error)


if __name__ == "__main__":
    unittest.main(verbosity=1)
