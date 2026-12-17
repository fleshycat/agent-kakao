"""Run with PYTHONPATH=. python tests/winsignals_check.py on Linux or Windows.

Only synthetic process/window metadata and text are used; no desktop is touched.
"""

import ctypes
from dataclasses import replace
import math
import types
import unittest
from unittest.mock import Mock, patch

from agent_kakao.backends import winsignals as win
from agent_kakao.errors import KakaoError


def popup(**changes):
    base = win._Window(100, 42, "SyntheticPopup", 50100,
                       win.WS_POPUP | win.WS_VISIBLE,
                       win.WS_EX_NOACTIVATE | win.WS_EX_TOOLWINDOW,
                       (10, 20, 330, 140), root=100)
    return replace(base, **changes)


def static(hwnd=101, rect=(20, 30, 320, 50), **changes):
    base = win._Window(hwnd, 42, "Static", 49177,
                       win.WS_CHILD | win.WS_VISIBLE, 0, rect,
                       parent=100, root=100, standard_static=True)
    return replace(base, **changes)


def alert(height=0, **changes):
    """The alert of KakaoTalk 26.10.0.5364 on Windows 11, as observed: 0 px high when shown, one native child."""
    return popup(**{"cls": "EVA_Window_Dblclk", "style": 0x94000000, "exstyle": 0x00080088,
                    "rect": (1600, 1000 - height, 1910, 1000), **changes})


def reply_box(**changes):
    return static(**{"cls": "RICHEDIT50W", "standard_static": False, **changes})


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
        self.texts = {101: "Fixture room", 102: "Fixture preview \U0001f642"}
        self.reads, self.attached, self.detached = [], [], []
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

    def text(self, child, identity, deadline):
        self.reads.append((child.hwnd, identity, deadline))
        assert child.cls == "Static" and child.parent == 100
        return self.texts.get(child.hwnd)

    def preview_layout(self):
        self.child_map[100] = [static(), static(102, (20, 60, 320, 120))]
        self.windows.update((child.hwnd, child) for child in self.child_map[100])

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

    def test_default_popup_contains_no_text_and_never_reads_it(self):
        self.desktop.preview_layout()
        self.desktop.at(0.05, self.desktop.emit)
        result = self.run_events()
        self.assertEqual(result[0], {"kind": "status", "running": True})
        self.assertEqual(set(result[1]), {"kind", "key", "width", "height"})
        self.assertEqual((result[1]["width"], result[1]["height"]), (320, 120))
        self.assertEqual(self.desktop.reads, [])
        self.assertNotIn("Fixture", str(result))
        self.assertEqual(self.desktop.attached, self.desktop.detached)

    def test_existing_popup_is_not_reported_without_show_event(self):
        self.assertEqual(self.run_events(), [{"kind": "status", "running": True}])

    def test_preview_reads_only_verified_two_static_children(self):
        self.desktop.preview_layout()
        self.desktop.child_map[100].reverse()  # Geometric order, not enumeration order.
        self.desktop.at(0.05, self.desktop.emit)
        result = self.run_events(preview=True)
        self.assertEqual(result[1]["title"], "Fixture room")
        self.assertEqual(result[1]["text"], "Fixture preview \U0001f642")
        self.assertEqual([read[0] for read in self.desktop.reads], [101, 102, 101])
        self.assertTrue(all(read[2] <= 0.3 for read in self.desktop.reads))

    def test_unsupported_preview_layouts_do_not_read_any_text(self):
        layouts = [
            [], [static()],
            [static(), static(102, (20, 60, 320, 120)), static(103)],
            [static(), static(102, (20, 60, 320, 120), visible=False)],
            [static(), static(102, (20, 60, 320, 120), cls="CustomCanvas")],
            [static(), static(102, (20, 60, 320, 120), parent=101)],
            [static(), static(102, (20, 60, 320, 120), standard_static=False)],
            [static(), static(102, (20, 60, 320, 120), style=win.WS_CHILD | 3)],
            [static(), static(102, (20, 60, 320, 120), style=win.WS_CHILD | 0x100)],
            [static(), static(102, (20, 60, 320, 120), style=win.WS_CHILD | 0x10000)],
            [static(), static(102, (20, 40, 320, 120))],
            [static(), static(102, (60, 60, 320, 120))],
            [static(), static(102, (20, 60, 340, 120))],
        ]
        for layout in layouts:
            with self.subTest(layout=layout):
                self.desktop.child_map[100] = layout
                self.assertIsNone(win._preview(self.desktop, popup(), 123, 0.3))
        self.assertEqual(self.desktop.reads, [])

    def test_mixed_custom_layout_is_signal_only(self):
        self.desktop.child_map[100] = [static(), static(102, cls="CustomCanvas")]
        self.desktop.at(0.05, self.desktop.emit)
        result = self.run_events(preview=True)
        self.assertEqual(len(result), 2)
        self.assertNotIn("title", result[1])
        self.assertEqual(self.desktop.reads, [])

    def test_timeout_empty_or_ambiguous_preview_never_leaks_partial_text(self):
        self.desktop.preview_layout()
        for title, text in [("Fixture room", None), ("Fixture room", ""),
                            ("\nAmbiguous title", "body"), ("a" * 257, "body")]:
            with self.subTest(title=title, text=text):
                self.desktop.texts = {101: title, 102: text}
                self.assertIsNone(win._preview(self.desktop, popup(), 123, 0.3))

    def test_layout_change_after_text_read_discards_all_content(self):
        self.desktop.preview_layout()
        original = self.desktop.text

        def changed(child, identity, deadline):
            value = original(child, identity, deadline)
            self.desktop.windows[100] = replace(popup(), rect=(10, 20, 340, 140))
            return value

        self.desktop.text = changed
        self.assertIsNone(win._preview(self.desktop, popup(), 123, 0.3))

    def test_reused_popup_room_change_discards_all_content(self):
        self.desktop.preview_layout()
        original = self.desktop.text

        def changed(child, identity, deadline):
            value = original(child, identity, deadline)
            if child.hwnd == 102:
                self.desktop.texts[101] = "Different fixture room"
            return value

        self.desktop.text = changed
        self.desktop.at(0.05, self.desktop.emit)
        result = self.run_events(preview=True)
        self.assertNotIn("title", result[1])
        self.assertNotIn("text", result[1])
        self.assertEqual([read[0] for read in self.desktop.reads], [101, 102, 101])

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
        self.assertEqual(self.desktop.reads, [])

    def test_active_or_foreign_owned_popup_is_rejected(self):
        self.desktop.active = 100
        self.assertFalse(win._candidate(self.desktop, popup()))
        self.desktop.active = 0
        self.desktop.windows[10] = popup(hwnd=10, pid=99)
        self.assertFalse(win._candidate(self.desktop, popup(owner=10)))
        self.desktop.windows[10] = popup(hwnd=10)
        self.assertTrue(win._candidate(self.desktop, popup(owner=10)))

    def test_standard_inputs_even_hidden_never_read_or_emit(self):
        for cls in ("Edit", "RICHEDIT50W", "RichEdit20W", "ComboBox", "Button",
                    "ListBox", "SysListView32", "SysTreeView32", "#32770"):
            with self.subTest(cls=cls):
                self.desktop.child_map[100] = [static(cls=cls, visible=False)]
                self.assertFalse(win._candidate(self.desktop, popup()))
        self.assertEqual(self.desktop.reads, [])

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
        for preview in (False, True):
            with self.subTest(preview=preview):
                result = self.run_events(duration=1.5, preview=preview)
                self.assertEqual([event["kind"] for event in result], ["status", "popup"])
                self.assertEqual((result[1]["width"], result[1]["height"]), (310, 138))
                self.assertEqual(set(result[1]), {"kind", "key", "width", "height"})
                self.clock.now = 0
                self.unroll(0, 16, 56, 97, 138)
        self.assertEqual(self.desktop.reads, [])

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
        self.assertEqual(self.desktop.reads, [])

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
        self.assertEqual(self.desktop.reads, [])

    def test_same_process_child_event_and_foreign_pid_event_are_rejected(self):
        self.desktop.windows[101] = static()
        self.desktop.windows[200] = popup(hwnd=200, root=200, pid=99)
        self.desktop.at(0.05, lambda: self.desktop.emit(hwnd=101))
        self.desktop.at(0.10, lambda: self.desktop.emit(hwnd=200))
        self.assertEqual(len(self.run_events(preview=True)), 1)
        self.assertEqual(self.desktop.reads, [])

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
    def test_runtime_static_class_atom_and_boolean_only_platforms_fail_closed(self):
        class Function:
            def __init__(self, implementation=lambda *_: 1):
                self.implementation = implementation

            def __call__(self, *args):
                return self.implementation(*args)

        class DLL:
            def __getattr__(self, name):
                function = Function()
                setattr(self, name, function)
                return function

        for returned_atom, child_atom, expected in ((49177, 49177, True),
                                                    (49200, 49177, False),
                                                    (1, 49177, False),
                                                    (0, 49177, False),
                                                    (0x10000, 49177, False)):
            with self.subTest(returned_atom=returned_atom, child_atom=child_atom):
                native = object.__new__(win._Native)
                native.u, native.k = DLL(), DLL()
                native.callback_type = ctypes.CFUNCTYPE(None)
                native.u.GetClassInfoExW = Function(lambda *_: returned_atom)

                def pid(_hwnd, pointer):
                    pointer._obj.value = 42
                    return 1

                def rect(_hwnd, pointer):
                    pointer._obj.left, pointer._obj.top = 20, 30
                    pointer._obj.right, pointer._obj.bottom = 320, 50
                    return 1

                def classname(_hwnd, buffer, _size):
                    buffer.value = "Static"
                    return 6

                native.u.GetWindowThreadProcessId = Function(pid)
                native.u.GetWindowRect = Function(rect)
                native.u.GetClassNameW = Function(classname)
                suffix = "PtrW" if ctypes.sizeof(ctypes.c_void_p) == 8 else "W"
                setattr(native.u, "GetWindowLong" + suffix, Function(lambda *_: win.WS_CHILD))
                setattr(native.u, "GetClassLong" + suffix, Function(lambda *_: child_atom))
                native._bind()
                self.assertEqual(native.window(101).standard_static, expected)
                self.assertNotIn("GetWindowTextW", vars(native.u))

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

    def text_api(self, value="Synthetic \U0001f642", fail_message=None, changed=False):
        native = object.__new__(win._Native)
        window = static()
        calls = []
        native.window = lambda hwnd: window if hwnd == window.hwnd else popup()
        native.identity = lambda _pid: 123
        units = len(value.encode("utf-16-le")) // 2

        def send(hwnd, message, size, address, flags, timeout, result):
            calls.append((hwnd, message, flags, timeout))
            if message == fail_message:
                return 0
            result._obj.value = units + int(changed and len(calls) == 3)
            if message == win.WM_GETTEXT:
                buffer = ctypes.create_unicode_buffer(value)
                ctypes.memmove(address, buffer, ctypes.sizeof(buffer))
            return 1

        native.u = types.SimpleNamespace(SendMessageTimeoutW=send)
        return native, window, calls

    def test_text_uses_only_bounded_read_messages_and_accepts_utf16_emoji(self):
        native, window, calls = self.text_api()
        with patch.object(win.time, "monotonic", return_value=0):
            self.assertEqual(native.text(window, 123, 0.1), "Synthetic \U0001f642")
        self.assertEqual([call[1] for call in calls], [win.WM_GETTEXTLENGTH, win.WM_GETTEXT,
                                                     win.WM_GETTEXTLENGTH])
        self.assertTrue(all(call[0] == 101 and call[2] == win.SMTO_FLAGS
                            and 0 < call[3] <= 40 for call in calls))

    def test_timeouts_changed_lengths_and_deadline_discard_text(self):
        for options in ({"fail_message": win.WM_GETTEXTLENGTH},
                        {"fail_message": win.WM_GETTEXT}, {"changed": True},
                        {"value": "a" * (win._MAX_TEXT + 1)}):
            with self.subTest(options=options):
                native, window, _ = self.text_api(**options)
                with patch.object(win.time, "monotonic", return_value=0):
                    self.assertIsNone(native.text(window, 123, 0.1))
        native, window, calls = self.text_api()
        with patch.object(win.time, "monotonic", return_value=1):
            self.assertIsNone(native.text(window, 123, 0.1))
        self.assertEqual(calls, [])

    def test_text_never_reads_edit_password_impostor_or_reused_pid(self):
        for changes in ({"cls": "Edit"}, {"standard_static": False},
                        {"pid": 99}, {"parent": 999}, {"style": win.WS_CHILD | 3}):
            with self.subTest(changes=changes):
                native, window, calls = self.text_api()
                with patch.object(win.time, "monotonic", return_value=0):
                    self.assertIsNone(native.text(replace(window, **changes), 123, 0.1))
                self.assertEqual(calls, [])
        native, window, calls = self.text_api()
        native.identity = lambda _: 999
        with patch.object(win.time, "monotonic", return_value=0):
            self.assertIsNone(native.text(window, 123, 0.1))
        self.assertEqual(calls, [])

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

        native.u.PeekMessageW = quit_message
        self.assertFalse(native.pump(0.01))
        native.u.MsgWaitForMultipleObjectsEx = lambda *_: 0xFFFFFFFF
        with self.assertRaises(KakaoError) as caught:
            native.pump(0.01)
        self.assertEqual(caught.exception.code, "signal_pump_failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
