"""Run with PYTHONPATH=. python tests/xsignals_check.py; synthetic data only."""
import ctypes as C
from dataclasses import replace
import io
import os
import select
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent_kakao.backends import xsignals as xs
from agent_kakao.errors import KakaoError


POPUP = xs._Window(288, 96, override=True, wm_class=xs._CLASS, pid=123)


def event(kind, window, *, synthetic=False, atom=0):
    result = xs._Event()
    result.type = kind
    result.structure.send_event = synthetic
    if kind == 28:
        result.property.window, result.property.atom = window, atom
    else:
        result.structure.window = window
    return result


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class FakeX:
    roots = (1,)

    def __init__(self, clock=None):
        self.clock = clock or Clock()
        self.windows = {1: (xs._Window(1024, 768), False)}
        self.parents = {1: 0}
        self.queue = []
        self.waits = []
        self.closed = False
        self.selected = []
        self.atoms = {}

    def add(self, window, info=POPUP, parent=1, has_class=True):
        self.windows[window] = (info, has_class)
        self.parents[window] = parent

    def atom(self, name):
        return self.atoms.setdefault(name, len(self.atoms) + 1)

    def watch(self, window):
        self.selected.append(window)

    def info(self, window):
        return self.windows.get(window)

    def attributes(self, window):
        info = self.info(window)
        return SimpleNamespace(map_state=2 if info[0].viewable else 0) if info else None

    def children(self, window, limit):
        return tuple(child for child, parent in self.parents.items() if parent == window)[:limit]

    def toplevel(self, window):
        for _ in range(xs._MAX_DEPTH):
            parent = self.parents.get(window)
            if parent in self.roots:
                return True
            if parent not in self.windows or self.windows[parent][1]:
                return False
            window = parent
        return False

    def pending(self):
        return len(self.queue)

    def next_event(self):
        return self.queue.pop(0)

    def wait(self, timeout):
        self.waits.append(timeout)
        self.clock.now += timeout

    def close(self):
        self.closed = True


class Filtering(unittest.TestCase):
    def test_positive_candidates(self):
        for info in (POPUP, replace(POPUP, types=frozenset({"NORMAL"})),
                     replace(POPUP, override=False, types=frozenset({"NOTIFICATION"})),
                     replace(POPUP, override=False, types=frozenset({"UTILITY"}))):
            with self.subTest(info=info):
                self.assertTrue(xs._candidate(info))

    def test_rejections(self):
        changes = [dict(width=1, height=1), dict(width=390, height=640),
                   dict(width=119), dict(height=39), dict(width=601), dict(height=301),
                   dict(width=180, height=240), dict(viewable=False), dict(input_output=False),
                   dict(hidden=True), dict(modal=True), dict(withdrawn=True), dict(metadata_ok=False),
                   dict(pid=0), dict(wm_class=(b"kakaotalk.exe",)),
                   dict(wm_class=(b"other.exe", b"kakaotalk.exe")),
                   dict(wm_class=(b"kakaotalk.exe", b"other.exe")), dict(override=False),
                   dict(override=False, types=frozenset({"NORMAL"})),
                   dict(types=frozenset({"DIALOG"})), dict(types=frozenset({"UNKNOWN"})),
                   dict(types=frozenset({"NOTIFICATION", "DIALOG"}))]
        changes.extend(dict(types=frozenset({kind})) for kind in xs._REJECT_TYPES)
        for change in changes:
            with self.subTest(change=change):
                self.assertFalse(xs._candidate(replace(POPUP, **change)))

    def test_process_verification(self):
        with patch.object(xs.os, "stat", return_value=SimpleNamespace(st_uid=os.getuid())), \
             patch("builtins.open", return_value=io.BytesIO(b"KakaoTalk.exe\n")) as read:
            self.assertTrue(xs._process_is_kakao(123))
            read.assert_called_once_with("/proc/123/comm", "rb")
        for comm in (b"python3\n", b"KakaoTalk.exe extra\n", b"KakaoTalk\n"):
            with patch.object(xs.os, "stat", return_value=SimpleNamespace(st_uid=os.getuid())), \
                 patch("builtins.open", return_value=io.BytesIO(comm)):
                self.assertFalse(xs._process_is_kakao(123))
        with patch.object(xs.os, "stat", side_effect=FileNotFoundError):
            self.assertFalse(xs._process_is_kakao(123))
        with patch.object(xs.os, "stat", return_value=SimpleNamespace(st_uid=os.getuid() + 1)):
            self.assertFalse(xs._process_is_kakao(123))
        for pid in (-1, 0, 2 ** 31):
            self.assertFalse(xs._process_is_kakao(pid))


class Observation(unittest.TestCase):
    def setUp(self):
        self.x = FakeX()
        self.watch = xs._Watch(self.x, float("inf"))
        self.process = patch.object(xs, "_process_is_kakao", return_value=True)
        self.process.start()
        self.addCleanup(self.process.stop)

    def test_baseline_and_dedup_per_showing(self):
        self.x.add(2)
        self.assertEqual(list(self.watch.scan(1)), [])
        self.assertEqual(list(self.watch.handle(event(19, 2))), [])
        self.x.windows[2] = (replace(POPUP, viewable=False), True)
        self.assertEqual(list(self.watch.handle(event(18, 2))), [])
        self.x.windows[2] = (POPUP, True)
        first = list(self.watch.handle(event(19, 2)))
        self.assertEqual(len(first), 1)
        self.assertEqual(set(first[0]), {"kind", "key", "width", "height"})
        self.assertEqual(list(self.watch.handle(event(19, 2))), [])
        self.assertEqual(list(self.watch.handle(event(22, 2))), [])
        # A WM's stale unmap during reparenting does not reset the showing.
        self.assertEqual(list(self.watch.handle(event(18, 2))), [])
        self.assertEqual(list(self.watch.handle(event(21, 2))), [])
        self.x.windows[2] = (replace(POPUP, viewable=False), True)
        list(self.watch.handle(event(18, 2)))
        self.x.windows[2] = (POPUP, True)
        second = list(self.watch.handle(event(19, 2)))
        self.assertEqual(len(second), 1)
        self.assertNotEqual(first[0]["key"], second[0]["key"])

    def test_reparented_client_and_ancestor_unmap(self):
        self.x.add(2, xs._Window(290, 100), has_class=False)
        self.x.add(3, parent=2)
        self.assertEqual(len(list(self.watch.handle(event(19, 2)))), 1)
        self.assertIn(2, self.x.selected)
        self.assertIn(3, self.x.selected)
        self.x.windows[2] = (xs._Window(290, 100, viewable=False), False)
        self.x.windows[3] = (replace(POPUP, viewable=False), True)
        list(self.watch.handle(event(18, 2)))
        self.assertFalse(self.watch.emitted)
        self.x.windows[2] = (xs._Window(290, 100), False)
        self.x.windows[3] = (POPUP, True)
        self.assertEqual(len(list(self.watch.handle(event(19, 2)))), 1)

    def test_application_children_and_class_only_spoof_are_rejected(self):
        self.x.add(2, replace(POPUP, height=640))
        self.x.add(3, parent=2)
        self.assertEqual(list(self.watch.handle(event(19, 3))), [])
        self.x.add(4)
        with patch.object(xs, "_process_is_kakao", return_value=False):
            self.assertEqual(list(self.watch.handle(event(19, 4))), [])

    def test_metadata_after_map_and_no_title_properties(self):
        self.x.add(2, replace(POPUP, pid=0))
        self.assertEqual(list(self.watch.handle(event(19, 2))), [])
        self.x.windows[2] = (POPUP, True)
        title = self.x.atom("_NET_WM_NAME")
        self.assertEqual(list(self.watch.handle(event(28, 2, atom=title))), [])
        pid = self.x.atom("_NET_WM_PID")
        self.assertEqual(len(list(self.watch.handle(event(28, 2, atom=pid)))), 1)

    def test_synthetic_events_and_destroy_races(self):
        self.x.add(2)
        self.assertEqual(list(self.watch.handle(event(19, 2, synthetic=True))), [])
        self.x.windows.pop(2)
        self.assertEqual(list(self.watch.handle(event(19, 2))), [])
        self.assertEqual(list(self.watch.handle(event(18, 2))), [])
        self.assertEqual(list(self.watch.handle(event(17, 2))), [])
        self.assertNotIn(2, self.watch.watched)

    def test_bounded_tracking_and_depth(self):
        for index in range(2, 50):
            self.x.add(index)
        with patch.object(xs, "_MAX_WINDOWS", 8):
            self.assertLessEqual(len(list(self.watch.scan(1, new=True))), 7)
            self.assertLessEqual(len(self.watch.watched), 8)
            for index in range(50, 70):
                self.x.add(index)
                self.assertEqual(list(self.watch.handle(event(19, index))), [])
        for index in range(2, 50):
            list(self.watch.handle(event(17, index)))
        self.assertEqual(self.watch.watched, {1})


class Lifetimes(unittest.TestCase):
    def test_preview_and_invalid_duration_fail_before_display_open(self):
        with patch.object(xs, "_X11", side_effect=AssertionError("display opened")):
            with self.assertRaises(KakaoError) as caught:
                next(xs.events(preview=True))
            self.assertEqual(caught.exception.code, "unsupported_preview")
            for duration in (-1, float("inf"), float("nan"), "1", True, 10 ** 500):
                with self.subTest(duration=duration), self.assertRaises(KakaoError) as caught:
                    next(xs.events(duration=duration))
                self.assertEqual(caught.exception.code, "invalid_args")

    def test_unavailable_display_and_nonlocal_display(self):
        for display in ("", "localhost:10", "example.invalid:0", ":not-a-number"):
            with patch.dict(os.environ, {"DISPLAY": display}), patch.object(xs.C, "CDLL") as library:
                with self.assertRaises(KakaoError) as caught:
                    next(xs.events(duration=0))
                self.assertEqual(caught.exception.code, "x11_unavailable")
                library.assert_not_called()

    def test_status_start_stop_heartbeat_and_duration(self):
        clock, x = Clock(), FakeX()
        x.clock = clock
        def running():
            return 2 <= clock.now < 4
        with patch.object(xs, "_X11", return_value=x), patch.object(xs.time, "monotonic", clock), \
             patch.object(xs, "_running", side_effect=running):
            output = list(xs.events(duration=15))
        self.assertEqual(output, [{"kind": "status", "running": False},
                                  {"kind": "status", "running": True},
                                  {"kind": "status", "running": False},
                                  {"kind": "status", "running": False}])
        self.assertEqual(clock.now, 15)
        self.assertTrue(all(0 < delay <= 1 for delay in x.waits))
        self.assertTrue(x.closed)

    def test_zero_duration_and_unlimited_generator_close(self):
        for duration in (0, None):
            x = FakeX()
            with patch.object(xs, "_X11", return_value=x), patch.object(xs, "_running", return_value=False):
                feed = xs.events(duration=duration)
                self.assertEqual(next(feed), {"kind": "status", "running": False})
                if duration == 0:
                    self.assertEqual(list(feed), [])
                else:
                    feed.close()
                self.assertTrue(x.closed)

    def test_read_error_closes_connection(self):
        x = FakeX()
        with patch.object(xs, "_X11", return_value=x), patch.object(xs, "_running", return_value=False):
            feed = xs.events(duration=1)
            next(feed)
            x.pending = lambda: (_ for _ in ()).throw(RuntimeError("synthetic failure"))
            with self.assertRaises(RuntimeError):
                next(feed)
            self.assertTrue(x.closed)

    def test_event_flood_does_not_starve_timeout_or_status(self):
        clock, x = Clock(), FakeX()
        x.clock = clock
        x.pending = lambda: 1
        def next_event():
            clock.now += 0.01
            return event(17, 999)
        x.next_event = next_event
        with patch.object(xs, "_X11", return_value=x), patch.object(xs.time, "monotonic", clock), \
             patch.object(xs, "_running", return_value=False):
            output = list(xs.events(duration=12))
        self.assertEqual(len(output), 2)
        self.assertLess(clock.now, 12.02)
        self.assertTrue(x.closed)


class Metadata(unittest.TestCase):
    def test_property_limits_validation_and_free(self):
        for actual, fmt, remaining, count, expected in (
            (6, 32, 0, 1, (123,)), (0, 0, 0, 0, None), (31, 32, 0, 1, False),
            (6, 8, 0, 1, False), (6, 32, 4, 1, False), (6, 32, 0, 2, False)):
            with self.subTest(actual=actual, fmt=fmt, remaining=remaining, count=count):
                x = object.__new__(xs._X11)
                x.display = 1
                x.atom = lambda name: 2
                buffer = (C.c_ulong * 2)(123, 456)
                freed, lengths = [], []
                def get(display, window, atom, offset, length, delete, requested,
                        actual_out, fmt_out, count_out, remaining_out, data_out):
                    lengths.append(length)
                    C.cast(actual_out, C.POINTER(C.c_ulong))[0] = actual
                    C.cast(fmt_out, C.POINTER(C.c_int))[0] = fmt
                    C.cast(count_out, C.POINTER(C.c_ulong))[0] = count
                    C.cast(remaining_out, C.POINTER(C.c_ulong))[0] = remaining
                    C.cast(data_out, C.POINTER(C.c_void_p))[0] = C.addressof(buffer)
                    return 0
                x.lib = SimpleNamespace(XGetWindowProperty=get, XFree=lambda data: freed.append(data.value))
                self.assertEqual(x.property(100, "_NET_WM_PID", 6, 32, 1), expected)
                self.assertEqual(lengths, [1])
                self.assertEqual(freed, [C.addressof(buffer)])

    def test_info_reads_only_fixed_content_free_metadata(self):
        x = object.__new__(xs._X11)
        x.attributes = lambda window: SimpleNamespace(width=288, height=96, map_state=2,
                                                      window_class=1, override_redirect=1)
        atoms = {}
        x.atom = lambda name: atoms.setdefault(name, len(atoms) + 1)
        values = {"WM_CLASS": b"KakaoTalk.exe\0KakaoTalk.exe\0", "_NET_WM_PID": (123,)}
        requested = []
        def prop(window, name, *args):
            requested.append(name)
            return values.get(name)
        x.property = prop
        info, has_class = x.info(100)
        self.assertTrue(has_class)
        self.assertTrue(xs._candidate(info))
        self.assertEqual(set(requested), {"WM_CLASS", "_NET_WM_PID", "_NET_WM_WINDOW_TYPE",
                                          "_NET_WM_STATE", "WM_STATE"})
        requested.clear()
        values["WM_CLASS"] = b"unrelated\0unrelated\0"
        self.assertFalse(xs._candidate(x.info(101)[0]))
        self.assertEqual(requested, ["WM_CLASS"])


class _SetAttributes(C.Structure):
    _fields_ = [("background_pixmap", C.c_ulong), ("background_pixel", C.c_ulong),
                ("border_pixmap", C.c_ulong), ("border_pixel", C.c_ulong),
                ("bit_gravity", C.c_int), ("win_gravity", C.c_int), ("backing_store", C.c_int),
                ("backing_planes", C.c_ulong), ("backing_pixel", C.c_ulong),
                ("save_under", C.c_int), ("event_mask", C.c_long),
                ("do_not_propagate_mask", C.c_long), ("override_redirect", C.c_int),
                ("colormap", C.c_ulong), ("cursor", C.c_ulong)]


@unittest.skipUnless(sys.platform == "linux" and shutil.which("Xvfb"), "local synthetic Xvfb is unavailable")
class RealX11(unittest.TestCase):
    """Private Xvfb and a named dummy process; never opens the user's display."""

    @classmethod
    def setUpClass(cls):
        cls.server = cls.process = cls.client = None
        cls.display_patch = None
        try:
            read_fd, write_fd = os.pipe()
            try:
                cls.server = subprocess.Popen([shutil.which("Xvfb"), "-displayfd", str(write_fd),
                                               "-screen", "0", "1024x768x24", "-nolisten", "tcp"],
                                              pass_fds=(write_fd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            finally:
                os.close(write_fd)
            try:
                if not select.select([read_fd], [], [], 5)[0]:
                    raise RuntimeError("Synthetic Xvfb did not become ready")
                number = os.read(read_fd, 32).decode("ascii").strip()
                if not number.isdecimal():
                    raise RuntimeError("Synthetic Xvfb did not report a display")
            finally:
                os.close(read_fd)
            cls.display_patch = patch.dict(os.environ, {"DISPLAY": ":" + number})
            cls.display_patch.start()
            script = ("import ctypes,sys; "
                      "assert ctypes.CDLL(None).prctl(15,b'KakaoTalk.exe',0,0,0)==0; "
                      "print('ready',flush=True); sys.stdin.buffer.read(1)")
            cls.process = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if not select.select([cls.process.stdout], [], [], 5)[0] or cls.process.stdout.readline() != b"ready\n":
                raise RuntimeError("Synthetic process did not become ready")
            cls.client = SimpleNamespace(lib=C.CDLL("libX11.so.6"))
            xs._X11._bind(cls.client)
            cls.client.display = cls.client.lib.XOpenDisplay((":" + number).encode("ascii"))
            if not cls.client.display:
                raise RuntimeError("Cannot open synthetic fixture display")
            lib = cls.client.lib
            for name, args, result in (
                ("XCreateSimpleWindow", [C.c_void_p, C.c_ulong, C.c_int, C.c_int, C.c_uint,
                                         C.c_uint, C.c_uint, C.c_ulong, C.c_ulong], C.c_ulong),
                ("XChangeWindowAttributes", [C.c_void_p, C.c_ulong, C.c_ulong, C.POINTER(_SetAttributes)], C.c_int),
                ("XChangeProperty", [C.c_void_p, C.c_ulong, C.c_ulong, C.c_ulong, C.c_int,
                                     C.c_int, C.c_void_p, C.c_int], C.c_int),
                ("XReparentWindow", [C.c_void_p, C.c_ulong, C.c_ulong, C.c_int, C.c_int], C.c_int),
                ("XMapWindow", [C.c_void_p, C.c_ulong], C.c_int),
                ("XUnmapWindow", [C.c_void_p, C.c_ulong], C.c_int),
                ("XDestroyWindow", [C.c_void_p, C.c_ulong], C.c_int)):
                function = getattr(lib, name)
                function.argtypes, function.restype = args, result
            cls.root = lib.XRootWindow(cls.client.display, 0)
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        if cls.client and getattr(cls.client, "display", None):
            cls.client.lib.XCloseDisplay(cls.client.display)
            cls.client.display = None
        for process in (cls.process, cls.server):
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                for stream in (process.stdin, process.stdout):
                    if stream:
                        stream.close()
        if cls.display_patch:
            cls.display_patch.stop()

    def setUp(self):
        self.windows = []

    def tearDown(self):
        for window in reversed(self.windows):
            self.client.lib.XDestroyWindow(self.client.display, window)
        self.client.lib.XSync(self.client.display, 0)

    def atom(self, name):
        return self.client.lib.XInternAtom(self.client.display, name.encode("ascii"), 0)

    def prop(self, window, name, kind, value, fmt=32):
        data = C.create_string_buffer(value) if fmt == 8 else (C.c_ulong * len(value))(*value)
        self.client.lib.XChangeProperty(self.client.display, window, self.atom(name), kind,
                                        fmt, 0, C.cast(data, C.c_void_p), len(value))

    def window(self, width=288, height=96, *, override=True, kind="NORMAL", parent=None,
               wm_class=b"kakaotalk.exe\0kakaotalk.exe\0", pid=None):
        lib, display = self.client.lib, self.client.display
        window = lib.XCreateSimpleWindow(display, self.root if parent is None else parent,
                                         20, 20, width, height, 0, 0, 0)
        self.windows.append(window)
        if override:
            attrs = _SetAttributes(override_redirect=1)
            lib.XChangeWindowAttributes(display, window, 1 << 9, C.byref(attrs))
        if wm_class is not None:
            self.prop(window, "WM_CLASS", 31, wm_class, 8)
        self.prop(window, "_NET_WM_PID", 6, (self.process.pid if pid is None else pid,))
        if kind is not None:
            self.prop(window, "_NET_WM_WINDOW_TYPE", 4, (self.atom("_NET_WM_WINDOW_TYPE_" + kind),))
        return window

    def map(self, window):
        self.client.lib.XMapWindow(self.client.display, window)
        self.client.lib.XSync(self.client.display, 0)

    def test_real_class_pid_reparenting_filters_and_teardown(self):
        # A preexisting candidate is baseline only, including when its metadata changes.
        self.map(self.window())
        feed = xs.events(duration=0.35)
        self.assertEqual(next(feed), {"kind": "status", "running": True})
        popup = self.window()
        self.map(popup)
        self.map(self.window(390, 640, kind="DIALOG"))
        self.map(self.window(390, 640, kind="NORMAL", override=False))
        self.map(self.window(1, 1))
        self.map(self.window(override=False))
        self.map(self.window(wm_class=b"other.exe\0other.exe\0"))
        self.map(self.window(pid=os.getpid()))  # Class-only spoof does not match comm.
        frame = self.window(320, 150, wm_class=None, kind=None, override=False)
        child = self.window(override=False, kind="NOTIFICATION")
        self.client.lib.XReparentWindow(self.client.display, child, frame, 0, 0)
        self.map(child)
        self.map(frame)
        # A matching small child inside an app client is still a control.
        parent = self.window(390, 640, override=False)
        self.map(parent)
        self.map(self.window(parent=parent))
        # A mapped/destroyed race may be invisible to the observer but cannot kill it.
        vanished = self.window()
        self.map(vanished)
        self.client.lib.XDestroyWindow(self.client.display, vanished)
        self.windows.remove(vanished)
        self.client.lib.XSync(self.client.display, 0)
        output = list(feed)
        self.assertEqual(len(output), 2, output)
        self.assertTrue(all(item["kind"] == "popup" for item in output))
        self.assertTrue(all(set(item) == {"kind", "key", "width", "height"} for item in output))
        self.assertEqual(len({item["key"] for item in output}), 2)
        self.assertFalse(xs._ACTIVE.locked())
        # Closing while paused on the first status also releases the connection.
        again = xs.events()
        next(again)
        again.close()
        self.assertFalse(xs._ACTIVE.locked())


if __name__ == "__main__":
    unittest.main(verbosity=2)
