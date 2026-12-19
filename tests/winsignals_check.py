"""Run with PYTHONPATH=. python tests/winsignals_check.py on Linux or Windows.

Only synthetic process/window metadata is used; no desktop is touched.
"""

import ctypes
from dataclasses import replace
import math
from pathlib import Path
import types
import unittest
from unittest.mock import Mock, patch

from agent_kakao.backends import winsignals as win
from agent_kakao.errors import KakaoError


def popup(**changes):
    base = win._Window(100, 42, "SyntheticPopup",
                       win.WS_POPUP | win.WS_VISIBLE,
                       win.WS_EX_NOACTIVATE | win.WS_EX_TOOLWINDOW | win.WS_EX_TOPMOST,
                       (10, 20, 330, 140), root=100)
    return replace(base, **changes)


def static(hwnd=101, rect=(20, 30, 320, 50), **changes):
    base = win._Window(hwnd, 42, "Static",
                       win.WS_CHILD | win.WS_VISIBLE, 0, rect,
                       parent=100, root=100)
    return replace(base, **changes)


def alert(height=0, **changes):
    """The alert of KakaoTalk 26.10.0.5364 on Windows 11, as observed: 0 px high when shown, one native child."""
    return popup(**{"cls": "EVA_Window_Dblclk", "style": 0x94000000, "exstyle": 0x00080088,
                    "rect": (1600, 1000 - height, 1910, 1000), **changes})


def reply_box(**changes):
    return static(**{"cls": "RICHEDIT50W", **changes})


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Desktop:
    def __init__(self, clock, running=True):
        self.clock = clock
        self.process_map = {42: 123} if running else {}
        self.windows = {100: popup()}
        self.child_map = {100: []}
        self.attached, self.detached = [], []
        self.callbacks, self.scheduled = {}, []
        self.active, self.serial, self.fail_pid = 0, 0, None
        self.stop, self.pump_error = False, None

    def processes(self):
        return self.process_map.copy()

    def identity(self, pid):
        return self.process_map.get(pid)

    def attach(self, pid, receive):
        if pid == self.fail_pid:
            raise KakaoError("signal_hook_failed", "Synthetic hook failure")
        self.serial += 1
        hook = pid, self.serial
        self.callbacks[hook] = receive
        self.attached.append(hook)
        return hook

    def detach(self, hook):
        self.detached.append(hook)
        self.callbacks.pop(hook)

    def window(self, hwnd):
        return self.windows.get(hwnd)

    def children(self, hwnd):
        return self.child_map.get(hwnd, []).copy()

    def foreground(self):
        return self.active

    def emit(self, event=win.EVENT_OBJECT_SHOW, hwnd=100, pid=42):
        for hook, callback in tuple(self.callbacks.items()):
            if hook[0] == pid:
                callback(event, hwnd)

    def at(self, when, action):
        self.scheduled.append((when, action))
        self.scheduled.sort(key=lambda item: item[0])

    def pump(self, seconds):
        if self.pump_error:
            raise self.pump_error
        self.clock.now += seconds
        while self.scheduled and self.scheduled[0][0] <= self.clock.now + 1e-9:
            _, action = self.scheduled.pop(0)
            action()
        return not self.stop


class Signals(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.desktop = Desktop(self.clock)
        self.native = patch.object(win, "_Native", return_value=self.desktop)
        self.timer = patch.object(win.time, "monotonic", self.clock)
        self.native.start()
        self.timer.start()
        self.addCleanup(self.native.stop)
        self.addCleanup(self.timer.stop)

    def run_events(self, **options):
        return list(win.events(duration=options.pop("duration", 0.3), **options))

    def test_popup_signal_has_only_an_opaque_key_and_its_size(self):
        self.desktop.at(0.05, self.desktop.emit)
        result = self.run_events()
        self.assertEqual(result[0], {"kind": "status", "running": True})
        self.assertEqual(set(result[1]), {"kind", "key", "width", "height"})
        self.assertEqual((result[1]["width"], result[1]["height"]), (320, 120))
        self.assertEqual(self.desktop.attached, self.desktop.detached)

    def test_existing_popup_is_not_reported_without_show_event(self):
        self.assertEqual(self.run_events(), [{"kind": "status", "running": True}])

    def test_filters_normal_main_login_chat_dialog_and_tiny_windows(self):
        original = popup()
        rejected = [
            replace(original, visible=False), replace(original, root=9),
            replace(original, style=win.WS_VISIBLE),
            replace(original, exstyle=0),
            replace(original, exstyle=win.WS_EX_APPWINDOW | win.WS_EX_TOOLWINDOW),
            replace(original, exstyle=win.WS_EX_DLGMODALFRAME | win.WS_EX_TOOLWINDOW),
            replace(original, cls="#32770"), replace(original, cls="tooltips_class32"),
            replace(original, cls="#32768"), replace(original, cls="Static"),
            replace(original, rect=(0, 0, 32, 16)), replace(original, rect=(0, 0, 900, 200)),
            replace(original, rect=(0, 0, 800, 600)),
        ]
        for style in (win.WS_CHILD, win.WS_CAPTION, win.WS_THICKFRAME,
                      win.WS_SYSMENU, win.WS_MINIMIZEBOX, win.WS_MAXIMIZEBOX, win.WS_DISABLED):
            rejected.append(replace(original, style=original.style | style))
        for window in rejected:
            with self.subTest(window=window):
                self.assertFalse(win._candidate(self.desktop, window))

    def test_kakaotalk_own_menus_and_pickers_are_not_alerts(self):
        original = self.desktop.windows[100]
        for window in (replace(original, exstyle=win.WS_EX_NOACTIVATE | win.WS_EX_TOOLWINDOW),  # not kept on top
                       replace(original, cls="EVA_Menu")):
            with self.subTest(window=window):
                self.desktop.windows[100] = window
                self.assertFalse(win._candidate(self.desktop, window))

    def test_active_or_foreign_owned_popup_is_rejected(self):
        self.desktop.active = 100
        self.assertFalse(win._candidate(self.desktop, popup()))
        self.desktop.active = 0
        self.desktop.windows[10] = popup(hwnd=10, pid=99)
        self.assertFalse(win._candidate(self.desktop, popup(owner=10)))
        self.desktop.windows[10] = popup(hwnd=10)
        self.assertTrue(win._candidate(self.desktop, popup(owner=10)))

    def test_standard_inputs_even_hidden_never_emit(self):
        for cls in ("Edit", "RICHEDIT50W", "RichEdit20W", "ComboBox", "Button",
                    "ListBox", "SysListView32", "SysTreeView32", "#32770"):
            with self.subTest(cls=cls):
                self.desktop.child_map[100] = [static(cls=cls, visible=False)]
                self.assertFalse(win._candidate(self.desktop, popup()))

    def unroll(self, *heights, start=0.05, step=0.05, **changes):
        def grow(height, show=False):
            self.desktop.windows[100] = alert(height, **changes)
            if show:
                self.desktop.emit()
        self.desktop.child_map[100] = [reply_box()]
        for index, height in enumerate(heights):
            self.desktop.at(start + index * step, lambda h=height, first=not index: grow(h, first))

    def test_kakaotalk_alert_that_unrolls_is_reported_once_at_its_full_size(self):
        self.unroll(0, 16, 56, 97, 138)
        self.desktop.at(0.6, self.desktop.emit)  # shown again without a hide
        result = self.run_events(duration=1.5)
        self.assertEqual([event["kind"] for event in result], ["status", "popup"])
        self.assertEqual((result[1]["width"], result[1]["height"]), (310, 138))

    def test_popup_is_reported_when_it_is_put_on_top_shortly_after_it_shows_and_never_otherwise(self):
        plain = win.WS_EX_NOACTIVATE | win.WS_EX_TOOLWINDOW
        for later, expected in ((popup(), ["status", "popup"]), (popup(exstyle=plain), ["status"])):
            with self.subTest(expected=expected):
                self.clock.now = 0
                self.desktop.windows[100] = popup(exstyle=plain)
                self.desktop.at(0.05, self.desktop.emit)
                self.desktop.at(0.15, lambda: self.desktop.windows.__setitem__(100, later))
                self.assertEqual([event["kind"] for event in self.run_events(duration=1.5)], expected)

    def test_alert_reused_after_a_hide_is_a_new_signal(self):
        self.unroll(0, 138)
        self.desktop.at(0.4, lambda: self.desktop.emit(win.EVENT_OBJECT_HIDE))
        self.unroll(0, 138, start=0.5)
        self.assertEqual([event["kind"] for event in self.run_events(duration=1)], ["status", "popup", "popup"])

    def test_alert_that_never_unrolls_hides_or_turns_into_something_else_is_dropped(self):
        def vanish():
            self.desktop.windows.pop(100)

        def hide():
            self.desktop.windows[100] = alert(138, visible=False)
            self.desktop.emit(win.EVENT_OBJECT_HIDE)

        def chat():
            self.desktop.windows[100] = alert(138, style=0x96CF0000)

        def replaced():
            self.desktop.process_map[42] = 999

        for change in (lambda: None, vanish, hide, chat, replaced):
            with self.subTest(change=change):
                self.clock.now, self.desktop.process_map[42] = 0, 123
                self.unroll(0, 20)
                self.desktop.at(0.12, change)
                # Growing only after the wait is over is not an alert being animated in.
                self.desktop.at(2.5, lambda: self.desktop.windows.update({100: alert(138)}))
                self.assertNotIn("popup", [event["kind"] for event in self.run_events(duration=3)])

    def test_reply_box_is_accepted_only_in_the_alert_layout(self):
        self.desktop.child_map[100] = [reply_box()]
        for window in (alert(130), alert(82, exstyle=0x08080088)):  # both seen on a real desktop
            self.assertTrue(win._candidate(self.desktop, window))
        for window in (alert(0), alert(138, cls="EVA_Window"), alert(138, exstyle=0x00080080),
                       alert(138, exstyle=0x08000008), alert(138, style=0x960F0000), alert(700)):
            with self.subTest(window=window):
                self.assertFalse(win._candidate(self.desktop, window))
        for children in ([reply_box(cls="Edit")], [reply_box(), static(102)], [reply_box(), reply_box(hwnd=102)],
                         [reply_box(), static(102, cls="EVA_VH_ListControl_Dblclk")], [reply_box(parent=7)],
                         [reply_box(pid=99)]):
            with self.subTest(children=children):
                self.desktop.child_map[100] = children
                self.assertFalse(win._candidate(self.desktop, alert(138)))
        self.desktop.child_map[100], self.desktop.active = [reply_box()], 100
        self.assertFalse(win._candidate(self.desktop, alert(138)))  # the user is typing a quick reply

    def test_same_process_child_event_and_foreign_pid_event_are_rejected(self):
        self.desktop.windows[101] = static()
        self.desktop.windows[200] = popup(hwnd=200, root=200, pid=99)
        self.desktop.at(0.05, lambda: self.desktop.emit(hwnd=101))
        self.desktop.at(0.10, lambda: self.desktop.emit(hwnd=200))
        self.assertEqual(len(self.run_events()), 1)

    def test_duplicate_show_suppressed_hide_then_show_has_new_opaque_key(self):
        self.desktop.at(0.05, lambda: (self.desktop.emit(), self.desktop.emit()))
        self.desktop.at(0.10, lambda: self.desktop.emit(win.EVENT_OBJECT_HIDE))
        self.desktop.at(0.15, self.desktop.emit)
        result = self.run_events()
        self.assertEqual(len(result), 3)
        self.assertNotEqual(result[1]["key"], result[2]["key"])
        self.assertEqual(len(result[1]["key"]), 32)

    def test_absent_app_start_stop_reattach_and_heartbeat(self):
        self.desktop.process_map.clear()
        self.desktop.at(0.1, lambda: self.desktop.process_map.update({42: 123}))
        self.desktop.at(0.7, lambda: self.desktop.process_map.clear())
        self.desktop.at(1.2, lambda: self.desktop.process_map.update({43: 124}))
        result = self.run_events(duration=11.8)
        self.assertEqual([event["running"] for event in result], [False, True, False, True, True])
        self.assertEqual([hook[0] for hook in self.desktop.attached], [42, 43])
        self.assertEqual(self.desktop.attached, self.desktop.detached)
        self.assertLessEqual(self.clock.now, 11.80001)

    def test_pid_reuse_reattaches_and_discards_old_callbacks(self):
        old_callback = []

        def remember():
            old_callback.append(next(iter(self.desktop.callbacks.values())))
            self.desktop.emit()

        self.desktop.at(0.05, remember)
        self.desktop.at(0.2, lambda: self.desktop.process_map.update({42: 999}))
        self.desktop.at(0.6, lambda: old_callback[0](win.EVENT_OBJECT_SHOW, 100))
        self.desktop.at(0.7, self.desktop.emit)
        result = self.run_events(duration=0.9)
        self.assertEqual([item["kind"] for item in result], ["status", "popup", "status", "popup"])
        self.assertEqual(len(self.desktop.attached), 2)
        self.assertEqual(self.desktop.attached, self.desktop.detached)

    def test_process_identity_rechecked_before_emit(self):
        def replaced():
            self.desktop.emit()
            self.desktop.process_map[42] = 999

        self.desktop.at(0.05, replaced)
        self.assertEqual(len(self.run_events()), 1)

    def test_multiple_pids_are_scoped_and_all_unhooked_on_close(self):
        self.desktop.process_map[43] = 124
        iterator = win.events()
        self.assertEqual(next(iterator), {"kind": "status", "running": True})
        self.assertEqual(len(self.desktop.attached), 2)
        iterator.close()
        self.assertEqual(self.desktop.attached, self.desktop.detached)

    def test_partial_attach_failure_cleans_up_already_attached_process(self):
        self.desktop.process_map[43] = 124
        self.desktop.fail_pid = 43
        with self.assertRaises(KakaoError) as caught:
            self.run_events()
        self.assertEqual(caught.exception.code, "signal_hook_failed")
        self.assertEqual(self.desktop.attached, self.desktop.detached)

    def test_pump_failure_and_quit_clean_up(self):
        self.desktop.pump_error = KakaoError("signal_pump_failed", "Synthetic failure")
        with self.assertRaises(KakaoError):
            self.run_events()
        self.assertEqual(self.desktop.attached, self.desktop.detached)
        self.desktop.pump_error, self.desktop.stop = None, True
        self.assertEqual(len(self.run_events()), 1)
        self.assertEqual(self.desktop.attached, self.desktop.detached)

    def test_deadline_and_zero_duration(self):
        self.assertEqual(len(self.run_events(duration=0)), 1)
        self.assertEqual(self.clock.now, 0)
        self.run_events(duration=0.127)
        self.assertLessEqual(self.clock.now, 0.127001)

    def test_invalid_duration_has_safe_error(self):
        for duration in (-1, math.inf, -math.inf, math.nan, "secret-invalid", object()):
            with self.subTest(duration=duration), self.assertRaises(KakaoError) as caught:
                self.run_events(duration=duration)
            self.assertEqual(caught.exception.code, "invalid_duration")
            self.assertNotIn("secret", str(caught.exception))


class Native(unittest.TestCase):
    def test_no_window_text_api_exists_in_the_backend(self):
        source = Path(win.__file__).read_text("utf-8")
        for name in ("GetWindowText", "SendMessage", "GETTEXT", "GetDlgItemText", "OpenClipboard"):
            self.assertNotIn(name, source)

    def test_non_windows_import_is_safe_and_events_reports_unsupported(self):
        with patch.object(win.sys, "platform", "linux"):
            with self.assertRaises(KakaoError) as caught:
                next(win.events(duration=0))
        self.assertEqual(caught.exception.code, "unsupported_platform")

    def test_exact_executable_basename(self):
        for path in (r"C:\Program Files\KakaoTalk\KakaoTalk.exe", r"Z:\fixture\KAKAOTALK.EXE"):
            self.assertTrue(win._is_kakao(path))
        for path in ("", "KakaoTalk.exe.bak", r"C:\KakaoTalk.exe\Other.exe", "otherKakaoTalk.exe"):
            self.assertFalse(win._is_kakao(path))

    def test_hooks_are_out_of_context_and_pid_scoped_with_no_dll(self):
        native = object.__new__(win._Native)
        native.callback_type = lambda fn: fn
        attached, detached, received = [], [], []

        def attach(*args):
            attached.append(args)
            return len(attached)

        native.u = types.SimpleNamespace(SetWinEventHook=attach, UnhookWinEvent=detached.append)
        hook = native.attach(42, lambda *args: received.append(args))
        for event, args in zip((win.EVENT_OBJECT_SHOW, win.EVENT_OBJECT_HIDE), attached):
            self.assertEqual((args[0], args[1], args[2], args[4:]), (event, event, None, (42, 0, 0)))
        callback = hook[1]
        callback(1, win.EVENT_OBJECT_SHOW, 100, -4, 0, 1, 1)
        callback(1, win.EVENT_OBJECT_SHOW, 100, 0, 1, 1, 1)
        callback(1, win.EVENT_OBJECT_SHOW, 0, 0, 0, 1, 1)
        self.assertEqual(received, [])
        callback(1, win.EVENT_OBJECT_SHOW, 100, 0, 0, 1, 1)
        self.assertEqual(received, [(win.EVENT_OBJECT_SHOW, 100)])
        native.detach(hook)
        self.assertEqual(detached, [1, 2])

    def test_partial_native_hook_failure_unhooks_and_keeps_safe_detail(self):
        native = object.__new__(win._Native)
        native.callback_type = lambda fn: fn
        detached = []
        native.u = types.SimpleNamespace(SetWinEventHook=Mock(side_effect=[88, 0]),
                                         UnhookWinEvent=detached.append)
        with self.assertRaises(KakaoError) as caught:
            native.attach(42, lambda *_: None)
        self.assertEqual(caught.exception.code, "signal_hook_failed")
        self.assertEqual(detached, [88])

    def identity_api(self, path=r"C:\fixture\KakaoTalk.exe", alive=True, query=True, times=True):
        native = object.__new__(win._Native)
        closed, opened = [], []

        def open_process(access, inherit, pid):
            opened.append((access, inherit, pid))
            return 77

        def image(_handle, _flags, buffer, _size):
            buffer.value = path
            return query

        def process_times(_handle, created, *_rest):
            created._obj.dwLowDateTime = 123
            return times

        native.k = types.SimpleNamespace(OpenProcess=open_process, CloseHandle=closed.append,
                                         WaitForSingleObject=lambda *_: 0x102 if alive else 0,
                                         QueryFullProcessImageNameW=image, GetProcessTimes=process_times)
        return native, opened, closed

    def test_process_path_and_creation_identity_and_handle_cleanup(self):
        native, opened, closed = self.identity_api()
        self.assertEqual(native.identity(42), 123)
        self.assertEqual(opened, [(0x00101000, False, 42)])
        self.assertEqual(closed, [77])
        for options in ({"path": r"C:\fixture\Impostor.exe"}, {"query": False},
                        {"times": False}, {"alive": False}):
            with self.subTest(options=options):
                native, _, closed = self.identity_api(**options)
                self.assertIsNone(native.identity(42))
                self.assertEqual(closed, [77])

    def test_snapshot_prefilters_names_but_requires_verified_path(self):
        native = object.__new__(win._Native)
        entries = iter([(41, "Other.exe"), (42, "KakaoTalk.exe"), (43, "KAKAOTALK.EXE")])
        closed = []

        def step(_snapshot, pointer):
            entry = next(entries, None)
            if entry is None:
                return False
            pointer._obj.pid, pointer._obj.exe = entry
            return True

        native.k = types.SimpleNamespace(CreateToolhelp32Snapshot=lambda *_: 77,
                                         Process32FirstW=step, Process32NextW=step,
                                         CloseHandle=closed.append)
        native.identity = Mock(side_effect=[None, 123])
        self.assertEqual(native.processes(), {43: 123})
        self.assertEqual([call.args for call in native.identity.call_args_list], [(42,), (43,)])
        self.assertEqual(closed, [77])

    def test_failed_snapshot_has_safe_error(self):
        native = object.__new__(win._Native)
        native.k = types.SimpleNamespace(CreateToolhelp32Snapshot=lambda *_: ctypes.c_void_p(-1).value)
        with self.assertRaises(KakaoError) as caught:
            native.processes()
        self.assertEqual(caught.exception.code, "signal_process_scan_failed")

    def test_child_enumeration_rejects_cycles_and_excessive_trees(self):
        native = object.__new__(win._Native)
        native.u = types.SimpleNamespace(GetWindow=lambda hwnd, cmd: 101 if cmd == 5 and hwnd == 100
                                         else (101 if cmd == 2 else 0))
        native.window = lambda hwnd: static(hwnd)
        self.assertIsNone(native.children(100))
        native.u.GetWindow = lambda hwnd, cmd: (101 if hwnd == 100 else 0) if cmd == 5 else hwnd + 1
        self.assertIsNone(native.children(100))

    def test_message_pump_is_bounded_and_handles_quit_or_wait_failure(self):
        native = object.__new__(win._Native)
        waited, dispatched = [], []

        def wait(*args):
            waited.append(args)
            return 0

        def peek(pointer, *_args):
            pointer._obj.message = 0x400
            return 1

        native.u = types.SimpleNamespace(MsgWaitForMultipleObjectsEx=wait,
                                         PeekMessageW=peek, TranslateMessage=lambda *_: None,
                                         DispatchMessageW=dispatched.append)
        self.assertTrue(native.pump(0.05))
        self.assertEqual(waited[0], (0, None, 50, 0x04FF, 0x0004))
        self.assertEqual(len(dispatched), win._MAX_EVENTS)

        def quit_message(pointer, *_args):
            pointer._obj.message = 0x12
            return 1

        def interrupted(*_):  # Ctrl-C lands while the hook callback runs
            def stop(*_):
                raise KeyboardInterrupt
            native.callback_type = lambda fn: fn
            native.u.SetWinEventHook = lambda *_: 1
            native.attach(42, stop)[1](1, win.EVENT_OBJECT_SHOW, 100, 0, 0, 1, 1)

        native.u.DispatchMessageW = interrupted
        self.assertRaises(KeyboardInterrupt, native.pump, 0.01)
        native.u.DispatchMessageW = dispatched.append
        native.u.PeekMessageW = lambda *_: interrupted() or 0  # the usual way: delivered while peeking, nothing posted
        self.assertRaises(KeyboardInterrupt, native.pump, 0.01)
        self.assertFalse(native.interrupted)
        native.u.PeekMessageW = quit_message
        self.assertFalse(native.pump(0.01))
        native.u.MsgWaitForMultipleObjectsEx = lambda *_: 0xFFFFFFFF
        with self.assertRaises(KakaoError) as caught:
            native.pump(0.01)
        self.assertEqual(caught.exception.code, "signal_pump_failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
