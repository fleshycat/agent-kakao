"""Experimental passive popup signals for Windows Python, including under Wine.

No app is launched and no input is sent. Only verified KakaoTalk.exe processes
receive out-of-context WinEvent hooks. A popup signal is a structural candidate,
not evidence of a message. Default operation never reads any window text.

The optional preview adapter recognizes only two direct standard Static text
controls, arranged vertically. This is an experimental structural convention,
not a claim about any version of KakaoTalk's notification layout. Unsupported
layouts remain signals without content. The caller must allowlist preview rooms
before output or delivery. Close the iterator when stopping early to unhook it.
"""

from collections import deque
import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass
import math
import ntpath
import secrets
import sys
import time

from ..errors import KakaoError


EVENT_OBJECT_SHOW, EVENT_OBJECT_HIDE = 0x8002, 0x8003
OBJID_WINDOW, CHILDID_SELF = 0, 0
WS_POPUP, WS_CHILD, WS_VISIBLE = 0x80000000, 0x40000000, 0x10000000
WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00080000
WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_DISABLED = 0x00020000, 0x00010000, 0x08000000
WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = 0x08000000, 0x00000080
WS_EX_APPWINDOW, WS_EX_DLGMODALFRAME = 0x00040000, 0x00000001
WS_EX_TOPMOST = 0x00000008
WM_GETTEXT, WM_GETTEXTLENGTH = 0x000D, 0x000E
SMTO_FLAGS = 0x0001 | 0x0002 | 0x0020  # BLOCK | ABORTIFHUNG | ERRORONEXIT
_POLL, _SCAN, _HEARTBEAT = 0.05, 0.5, 10.0
_SETTLE = 2.0  # KakaoTalk shows its alert 0 px high and then unrolls it
_MAX_CHILDREN, _MAX_EVENTS, _MAX_TEXT = 64, 256, 2048
_TEXT_BUDGET, _TEXT_TIMEOUT_MS = 0.25, 40
_UNSUPPORTED = "Windows Python with WinEvent support is required"


@dataclass(frozen=True)
class _Window:
    hwnd: int
    pid: int
    cls: str
    atom: int
    style: int
    exstyle: int
    rect: tuple
    parent: int = 0
    owner: int = 0
    root: int = 0
    visible: bool = True
    standard_static: bool = False


class _ClassInfo(ctypes.Structure):
    _fields_ = [("size", w.UINT), ("style", w.UINT), ("proc", ctypes.c_void_p),
                ("class_extra", ctypes.c_int), ("window_extra", ctypes.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE),
                ("background", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR),
                ("small_icon", w.HICON)]


def _is_kakao(path):
    return bool(path) and ntpath.basename(path).casefold() == "kakaotalk.exe"


def _input_class(cls):
    """Reject standard input, dialog and navigation surfaces without text reads."""
    cls = cls.casefold()
    return (cls.startswith(("edit", "richedit", "combobox"))
            or cls in {"#32770", "button", "listbox", "syslistview32",
                       "systreeview32", "systabcontrol32", "scrollbar",
                       "internet explorer_server"})


def _reply_box(window, children):
    """KakaoTalk 26.10 for Windows draws its alert itself and puts one native control in it, the quick reply box.
    A chat window has the same class and input, but also a message list, a caption and no tool window style."""
    return (window.cls == "EVA_Window_Dblclk"
            and window.exstyle & (WS_EX_TOOLWINDOW | WS_EX_TOPMOST) == WS_EX_TOOLWINDOW | WS_EX_TOPMOST
            and len(children) == 1 and children[0].cls == "RICHEDIT50W" and children[0].parent == window.hwnd)


def _size(window):
    left, top, right, bottom = window.rect
    return right - left, bottom - top


def _sized(window):
    width, height = _size(window)
    return 160 <= width <= 800 and 48 <= height <= 600 and width * height <= 320_000


def _unrolling(window):
    """Too small for now, so worth another look while it is animated in."""
    width, height = _size(window)
    return width <= 800 and height <= 600 and (width < 160 or height < 48)


def _candidate(api, window):
    return _shaped(api, window) and _sized(window)


def _shaped(api, window):
    """Everything about a popup candidate but its size."""
    if window is None or not window.visible or window.root != window.hwnd:
        return False
    style, exstyle = window.style, window.exstyle
    forbidden = (WS_CHILD | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU
                 | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_DISABLED)
    if (not style & WS_POPUP or style & forbidden
            or not exstyle & (WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            or exstyle & (WS_EX_APPWINDOW | WS_EX_DLGMODALFRAME)
            or _input_class(window.cls)
            or window.cls.casefold() in {"static", "tooltips_class32", "#32768"}
            or api.foreground() == window.hwnd):
        return False
    if window.owner:
        owner = api.window(window.owner)
        if owner is None or owner.pid != window.pid:
            return False
    children = api.children(window.hwnd)
    if children is None:
        return False
    # Input-bearing windows include normal main/login/chat/dialog layouts. Inspect
    # classes only, including hidden controls; never ask an Edit for its text.
    return (all(child.pid == window.pid for child in children)
            and (_reply_box(window, children) or not any(_input_class(child.cls) for child in children)))


def _static_text(window, parent):
    return (window.parent == parent.hwnd and window.pid == parent.pid
            and window.visible and window.cls.casefold() == "static"
            and window.standard_static and bool(window.style & WS_CHILD)
            and not window.style & (WS_POPUP | WS_DISABLED | 0x00010000)
            and not window.style & 0x0100  # SS_NOTIFY: an interactive Static
            and window.style & 0x1F in {0, 1, 2, 0x0B, 0x0C})


def _preview(api, window, identity, deadline):
    children = api.children(window.hwnd)
    if children is None or len(children) != 2:
        return None
    if not all(_static_text(child, window) for child in children):
        return None
    title, body = sorted(children, key=lambda child: child.rect[1])
    left, top, right, bottom = window.rect
    for child in (title, body):
        x1, y1, x2, y2 = child.rect
        if not (left <= x1 < x2 <= right and top <= y1 < y2 <= bottom):
            return None
    # Two aligned, nonoverlapping rows give exactly one geometric reading order.
    if (title.rect[3] > body.rect[1]
            or abs(title.rect[0] - body.rect[0]) > 4
            or abs(title.rect[2] - body.rect[2]) > 4):
        return None
    if api.identity(window.pid) != identity or api.window(window.hwnd) != window:
        return None
    values = [api.text(child, identity, deadline) for child in (title, body)]
    if (any(value is None or not value.strip() for value in values)
            or len(values[0]) > 256 or "\n" in values[0] or "\r" in values[0]):
        return None
    # A popup can be reused for another room without changing its handles or
    # layout. Never pair the old room title with a newly replaced preview.
    if api.text(title, identity, deadline) != values[0]:
        return None
    if (api.identity(window.pid) != identity or api.window(window.hwnd) != window
            or api.children(window.hwnd) != children):
        return None
    return {"title": values[0], "text": values[1]}


class _Native:
    """Small read-only ctypes seam, kept lazy so mocks run on Linux."""

    def __init__(self):
        if sys.platform != "win32":
            raise KakaoError("unsupported_platform", _UNSUPPORTED)
        try:
            self.u = ctypes.WinDLL("user32", use_last_error=True)
            self.k = ctypes.WinDLL("kernel32", use_last_error=True)
            self.callback_type = ctypes.WINFUNCTYPE(
                None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
            self._bind()
        except (AttributeError, OSError):
            raise KakaoError("unsupported_platform", _UNSUPPORTED) from None
        # Out-of-context callbacks are delivered on this thread's message queue.
        self.u.PeekMessageW(ctypes.byref(w.MSG()), None, 0, 0, 0)

    def _bind(self):
        def bind(dll, name, args, result):
            fn = getattr(dll, name)
            fn.argtypes, fn.restype = args, result

        for name, args, result in (
            ("SetWinEventHook", [w.DWORD, w.DWORD, w.HANDLE, self.callback_type,
                                 w.DWORD, w.DWORD, w.DWORD], w.HANDLE),
            ("UnhookWinEvent", [w.HANDLE], w.BOOL),
            ("GetWindowThreadProcessId", [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
            ("IsWindowVisible", [w.HWND], w.BOOL),
            ("GetWindowRect", [w.HWND, ctypes.POINTER(w.RECT)], w.BOOL),
            ("GetClassNameW", [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
            ("GetClassInfoExW", [w.HINSTANCE, w.LPCWSTR, ctypes.POINTER(_ClassInfo)], w.BOOL),
            ("GetParent", [w.HWND], w.HWND),
            ("GetWindow", [w.HWND, w.UINT], w.HWND),
            ("GetAncestor", [w.HWND, w.UINT], w.HWND),
            ("GetForegroundWindow", [], w.HWND),
            ("SendMessageTimeoutW", [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT,
                                     w.UINT, ctypes.POINTER(ctypes.c_size_t)], ctypes.c_ssize_t),
            ("PeekMessageW", [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT], w.BOOL),
            ("TranslateMessage", [ctypes.POINTER(w.MSG)], w.BOOL),
            ("DispatchMessageW", [ctypes.POINTER(w.MSG)], ctypes.c_ssize_t),
            ("MsgWaitForMultipleObjectsEx", [w.DWORD, ctypes.c_void_p, w.DWORD,
                                             w.DWORD, w.DWORD], w.DWORD),
        ):
            bind(self.u, name, args, result)
        suffix = "PtrW" if ctypes.sizeof(ctypes.c_void_p) == 8 else "W"
        self._style = getattr(self.u, "GetWindowLong" + suffix)
        self._style.argtypes, self._style.restype = [w.HWND, ctypes.c_int], ctypes.c_ssize_t
        self._atom = getattr(self.u, "GetClassLong" + suffix)
        self._atom.argtypes, self._atom.restype = [w.HWND, ctypes.c_int], ctypes.c_size_t
        info = _ClassInfo()
        info.size = ctypes.sizeof(info)
        # Wine returns the runtime class atom here (confirmed with an isolated
        # synthetic fixture). Windows documents only nonzero success: a platform
        # returning just TRUE cannot prove the atom and gets signal-only output.
        atom = self.u.GetClassInfoExW(None, "Static", ctypes.byref(info))
        self._static_atom = atom if 1 < atom <= 0xFFFF else None
        for name, args, result in (
            ("CreateToolhelp32Snapshot", [w.DWORD, w.DWORD], w.HANDLE),
            ("Process32FirstW", [w.HANDLE, ctypes.c_void_p], w.BOOL),
            ("Process32NextW", [w.HANDLE, ctypes.c_void_p], w.BOOL),
            ("OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            ("QueryFullProcessImageNameW", [w.HANDLE, w.DWORD, w.LPWSTR,
                                            ctypes.POINTER(w.DWORD)], w.BOOL),
            ("GetProcessTimes", [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4, w.BOOL),
            ("WaitForSingleObject", [w.HANDLE, w.DWORD], w.DWORD),
            ("CloseHandle", [w.HANDLE], w.BOOL),
        ):
            bind(self.k, name, args, result)

    def identity(self, pid):
        handle = self.k.OpenProcess(0x1000 | 0x00100000, False, pid)  # QUERY_LIMITED | SYNCHRONIZE
        if not handle:
            return None
        try:
            if self.k.WaitForSingleObject(handle, 0) != 0x102:  # WAIT_TIMEOUT: still running
                return None
            path, size = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
            if not self.k.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                return None
            if not _is_kakao(path.value):
                return None
            created, exited, kernel, user = (w.FILETIME() for _ in range(4))
            if not self.k.GetProcessTimes(handle, *(ctypes.byref(value)
                                                  for value in (created, exited, kernel, user))):
                return None
            return (created.dwHighDateTime << 32) | created.dwLowDateTime
        finally:
            self.k.CloseHandle(handle)

    def processes(self):
        class Entry(ctypes.Structure):
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("pid", w.DWORD),
                        ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                        ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
                        ("exe", w.WCHAR * 260)]

        snapshot = self.k.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
        if not snapshot or snapshot == ctypes.c_void_p(-1).value:
            raise KakaoError("signal_process_scan_failed", "Cannot enumerate Windows processes")
        found = {}
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(entry)
            more = self.k.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                if entry.pid and _is_kakao(entry.exe):
                    identity = self.identity(entry.pid)
                    if identity is not None:
                        found[entry.pid] = identity
                more = self.k.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            self.k.CloseHandle(snapshot)
        return found

    def attach(self, pid, receive):
        def callback(_hook, event, hwnd, obj, child, _thread, _stamp):
            if hwnd and obj == OBJID_WINDOW and child == CHILDID_SELF:
                receive(event, int(hwnd))

        callback = self.callback_type(callback)
        handles = []
        try:
            # Exact SHOW hook; a separate equally PID-scoped HIDE hook resets
            # per-show dedup without any desktop-wide event subscription.
            for event in (EVENT_OBJECT_SHOW, EVENT_OBJECT_HIDE):
                handle = self.u.SetWinEventHook(event, event, None, callback, pid, 0, 0)
                if not handle:
                    raise KakaoError("signal_hook_failed", "Cannot attach a passive popup event hook")
                handles.append(handle)
        except BaseException:
            self.detach((handles, callback))
            raise
        return handles, callback  # Keep the callback alive until after unhooking.

    def detach(self, hook):
        for handle in hook[0]:
            self.u.UnhookWinEvent(handle)

    def window(self, hwnd):
        pid, rect = w.DWORD(), w.RECT()
        if (not self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                or not self.u.GetWindowRect(hwnd, ctypes.byref(rect))):
            return None
        cls = ctypes.create_unicode_buffer(256)
        if not self.u.GetClassNameW(hwnd, cls, len(cls)):
            return None
        return _Window(int(hwnd), pid.value, cls.value, self._atom(hwnd, -32),
                       self._style(hwnd, -16) & 0xFFFFFFFF, self._style(hwnd, -20) & 0xFFFFFFFF,
                       (rect.left, rect.top, rect.right, rect.bottom),
                       int(self.u.GetParent(hwnd) or 0), int(self.u.GetWindow(hwnd, 4) or 0),
                       int(self.u.GetAncestor(hwnd, 2) or 0), bool(self.u.IsWindowVisible(hwnd)),
                       bool(cls.value.casefold() == "static" and self._static_atom
                            and self._atom(hwnd, -32) == self._static_atom))

    def children(self, parent):
        # GetWindow traversal is bounded, including on malformed/destroying trees.
        found, visited, pending = [], set(), [parent]
        while pending:
            hwnd = self.u.GetWindow(pending.pop(), 5)  # GW_CHILD
            while hwnd:
                hwnd = int(hwnd)
                if hwnd in visited or len(visited) >= _MAX_CHILDREN:
                    return None
                visited.add(hwnd)
                child = self.window(hwnd)
                if child is None:
                    return None
                found.append(child)
                pending.append(hwnd)
                hwnd = self.u.GetWindow(hwnd, 2)  # GW_HWNDNEXT
        return found

    def foreground(self):
        return int(self.u.GetForegroundWindow() or 0)

    def text(self, window, identity, deadline):
        """Only bounded read-only messages to a repeatedly verified Static."""
        def request(message, size=0, address=0):
            parent = self.window(window.parent)
            if (parent is None or self.window(window.hwnd) != window
                    or not _static_text(window, parent) or self.identity(window.pid) != identity):
                return None
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            result = ctypes.c_size_t()
            timeout = max(1, min(_TEXT_TIMEOUT_MS, int(remaining * 1000)))
            if not self.u.SendMessageTimeoutW(window.hwnd, message, size, address,
                                             SMTO_FLAGS, timeout, ctypes.byref(result)):
                return None
            return result.value

        length = request(WM_GETTEXTLENGTH)
        if length is None or not 0 < length <= _MAX_TEXT:
            return None
        buffer = ctypes.create_unicode_buffer(length + 1)
        copied = request(WM_GETTEXT, length + 1, ctypes.addressof(buffer))
        try:
            units = len(buffer.value.encode("utf-16-le")) // 2
        except UnicodeEncodeError:
            return None
        if copied != length or units != length or request(WM_GETTEXTLENGTH) != length:
            return None
        return buffer.value

    def pump(self, seconds):
        milliseconds = max(0, math.ceil(seconds * 1000))
        result = self.u.MsgWaitForMultipleObjectsEx(0, None, milliseconds, 0x04FF, 0x0004)
        if result == 0xFFFFFFFF:
            raise KakaoError("signal_pump_failed", "Cannot wait for popup events")
        message = w.MSG()
        for _ in range(_MAX_EVENTS):
            if not self.u.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                break
            if message.message == 0x0012:  # WM_QUIT
                return False
            self.u.TranslateMessage(ctypes.byref(message))
            self.u.DispatchMessageW(ctypes.byref(message))
        return True


def events(*, duration=None, preview=False):
    """Yield status and newly shown popup candidates, with no content by default."""
    if duration is not None:
        try:
            duration = float(duration)
        except (TypeError, ValueError, OverflowError):
            raise KakaoError("invalid_duration", "Duration must be finite and nonnegative") from None
        if not math.isfinite(duration) or duration < 0:
            raise KakaoError("invalid_duration", "Duration must be finite and nonnegative")
    api = _Native()
    deadline = math.inf if duration is None else time.monotonic() + duration
    hooks, seen, pending = {}, set(), deque(maxlen=_MAX_EVENTS)
    unrolling = {}  # key: (process identity, last size, since when, when to give up)

    def sync():
        found = api.processes()
        previous = {pid: identity for pid, (identity, _hook) in hooks.items()}
        for pid in tuple(hooks):
            if found.get(pid) != hooks[pid][0]:
                api.detach(hooks.pop(pid)[1])
                seen.difference_update(item for item in tuple(seen) if item[0] == pid)
                for key in [key for key in unrolling if key[0] == pid]:
                    del unrolling[key]
        for pid, identity in found.items():
            if pid not in hooks:
                def receive(event, hwnd, pid=pid, identity=identity):
                    if event in (EVENT_OBJECT_SHOW, EVENT_OBJECT_HIDE):
                        pending.append((pid, identity, event, hwnd))
                hooks[pid] = identity, api.attach(pid, receive)
        return found != previous

    def signal(key, identity, window):
        seen.add(key)
        width, height = _size(window)
        found = {"kind": "popup", "key": secrets.token_hex(16), "width": width, "height": height}
        if preview:
            content = _preview(api, window, identity, min(deadline, time.monotonic() + _TEXT_BUDGET))
            if content is not None:
                found.update(content)
        return found

    def unrolled():
        """Popups that were shown too small and have now kept a valid size for a moment."""
        for key, (identity, size, since, until) in tuple(unrolling.items()):
            pid, hwnd = key
            window, now = api.window(hwnd), time.monotonic()
            if (now >= until or window is None or window.pid != pid
                    or api.identity(pid) != identity or not _shaped(api, window)):
                del unrolling[key]
            elif _size(window) != size:
                unrolling[key] = identity, _size(window), now, until
            elif _sized(window) and now - since >= _POLL:
                del unrolling[key]
                yield key, identity, window

    try:
        sync()
        now = time.monotonic()
        next_scan, heartbeat = now + _SCAN, now + _HEARTBEAT
        yield {"kind": "status", "running": bool(hooks)}
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_scan:
                changed = sync()
                next_scan = time.monotonic() + _SCAN
                for item in tuple(seen):
                    window = api.window(item[1])
                    if window is None or not window.visible or window.pid != item[0]:
                        seen.discard(item)
                if changed or now >= heartbeat:
                    heartbeat = time.monotonic() + _HEARTBEAT
                    yield {"kind": "status", "running": bool(hooks)}
            while pending and time.monotonic() < deadline:
                pid, identity, event, hwnd = pending.popleft()
                if pid not in hooks or hooks[pid][0] != identity:
                    continue
                key = pid, hwnd
                if event == EVENT_OBJECT_HIDE:
                    seen.discard(key)
                    unrolling.pop(key, None)
                    continue
                window = api.window(hwnd)
                if (key in seen or key in unrolling or window is None or window.pid != pid
                        or api.identity(pid) != identity or not _shaped(api, window)):
                    continue
                if _unrolling(window):
                    if len(unrolling) < _MAX_EVENTS:
                        shown = time.monotonic()
                        unrolling[key] = identity, _size(window), shown, shown + _SETTLE
                    continue
                if not _sized(window):
                    continue
                found = signal(key, identity, window)
                if time.monotonic() < deadline:
                    yield found
            for item in unrolled():
                found = signal(*item)
                if time.monotonic() < deadline:
                    yield found
            remaining = min(_POLL, next_scan - time.monotonic(), deadline - time.monotonic())
            if remaining > 0 and not api.pump(remaining):
                break
    finally:
        for _identity, hook in hooks.values():
            api.detach(hook)
        pending.clear()
