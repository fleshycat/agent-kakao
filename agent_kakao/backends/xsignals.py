"""Passive, content-free X11 popup *candidates* for KakaoTalk under Wine.

Only window metadata and /proc process names are read. A small notification,
utility or override-redirect window is a heuristic, never evidence of a message.
WM_CLASS and _NET_WM_PID are client claims, not a security boundary; requiring a
matching local process rejects class-only lookalikes but cannot authenticate X11.
Existing windows form a baseline. No window names, text or input are accessed.
"""
from __future__ import annotations

import ctypes as C
import ctypes.util
from dataclasses import dataclass
import math
import os
import re
import select
import sys
import threading
import time
import uuid

from ..errors import KakaoError

_HEARTBEAT = 10.0
_PROCESS_INTERVAL = 1.0
_MAX_WINDOWS = 4096
_MAX_DEPTH = 4
_BATCH = 128
_MASK = (1 << 17) | (1 << 19) | (1 << 22)  # Structure, Substructure, Property
_ACTIVE = threading.Lock()
_CLASS = (b"kakaotalk.exe", b"kakaotalk.exe")
_TYPES = ("NORMAL", "DIALOG", "DESKTOP", "DOCK", "TOOLBAR", "MENU",
          "DROPDOWN_MENU", "POPUP_MENU", "TOOLTIP", "SPLASH", "DND",
          "NOTIFICATION", "UTILITY")
_REJECT_TYPES = frozenset(_TYPES) - {"NORMAL", "NOTIFICATION", "UTILITY"}


class _Attributes(C.Structure):
    _fields_ = [("x", C.c_int), ("y", C.c_int), ("width", C.c_int),
                ("height", C.c_int), ("border_width", C.c_int), ("depth", C.c_int),
                ("visual", C.c_void_p), ("root", C.c_ulong), ("window_class", C.c_int),
                ("bit_gravity", C.c_int), ("win_gravity", C.c_int), ("backing_store", C.c_int),
                ("backing_planes", C.c_ulong), ("backing_pixel", C.c_ulong),
                ("save_under", C.c_int), ("colormap", C.c_ulong), ("map_installed", C.c_int),
                ("map_state", C.c_int), ("all_event_masks", C.c_long),
                ("your_event_mask", C.c_long), ("do_not_propagate_mask", C.c_long),
                ("override_redirect", C.c_int), ("screen", C.c_void_p)]


_HEADER = [("type", C.c_int), ("serial", C.c_ulong), ("send_event", C.c_int),
           ("display", C.c_void_p)]


class _StructureEvent(C.Structure):
    # Create, destroy, map, unmap, configure and reparent share these first fields.
    _fields_ = _HEADER + [("parent", C.c_ulong), ("window", C.c_ulong)]


class _PropertyEvent(C.Structure):
    _fields_ = _HEADER + [("window", C.c_ulong), ("atom", C.c_ulong),
                         ("time", C.c_ulong), ("state", C.c_int)]


class _Event(C.Union):
    _fields_ = [("type", C.c_int), ("structure", _StructureEvent),
                ("property", _PropertyEvent), ("pad", C.c_long * 24)]


_ErrorHandler = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)


@dataclass(frozen=True)
class _Window:
    width: int
    height: int
    viewable: bool = True
    input_output: bool = True
    override: bool = False
    wm_class: tuple[bytes, ...] = ()
    pid: int = 0
    types: frozenset[str] = frozenset()
    hidden: bool = False
    modal: bool = False
    withdrawn: bool = False
    metadata_ok: bool = True


def _candidate(window: _Window) -> bool:
    """Conservative shape/type filtering, with no semantic message inference."""
    if not (window.metadata_ok and window.viewable and window.input_output):
        return False
    if window.wm_class != _CLASS or window.pid <= 0:
        return False
    if window.hidden or window.modal or window.withdrawn or window.types & _REJECT_TYPES:
        return False
    if "NORMAL" in window.types and not window.override:
        return False
    if window.types - {"NORMAL", "NOTIFICATION", "UTILITY"}:
        return False
    if not (window.override or window.types & {"NOTIFICATION", "UTILITY"}):
        return False
    return 120 <= window.width <= 600 and 40 <= window.height <= 300 and window.width >= window.height


def _process_is_kakao(pid: int) -> bool:
    if not 0 < pid <= 0x7fffffff:
        return False
    try:
        path = f"/proc/{pid}"
        if os.stat(path).st_uid != os.getuid():
            return False
        with open(path + "/comm", "rb") as process:
            return process.read(64).rstrip(b"\n").lower() == b"kakaotalk.exe"
    except (OSError, ValueError):
        return False  # Exit and PID reuse races fail closed.


def _running() -> bool:
    try:
        with os.scandir("/proc") as entries:
            return any(entry.name.isdecimal() and _process_is_kakao(int(entry.name)) for entry in entries)
    except OSError:
        return False


class _X11:
    """An owned Xlib connection; never selects redirect, input or exposure masks."""

    def __init__(self):
        self.display = None
        self._handler = None
        self._previous = None
        self._locked = False
        name = os.environ.get("DISPLAY", "")
        if sys.platform != "linux" or not re.fullmatch(r"(?:unix/?)?:[0-9]+(?:\.[0-9]+)?", name):
            raise KakaoError("x11_unavailable", "A local Linux X11 display is required")
        if not _ACTIVE.acquire(blocking=False):
            raise KakaoError("x11_unavailable", "An X11 observer is already active in this process")
        self._locked = True
        try:
            self.lib = C.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
            self._bind()
            self.display = self.lib.XOpenDisplay(name.encode("ascii"))
            if not self.display:
                raise KakaoError("x11_unavailable", "Cannot open the local X11 display")

            def on_error(display, error):
                # A window can disappear between any two requests. Xlib's default
                # handler would terminate the process for these ordinary races.
                if display != self.display and self._previous:
                    return _ErrorHandler(self._previous)(display, error)
                return 0

            self._handler = _ErrorHandler(on_error)
            self._previous = self.lib.XSetErrorHandler(C.cast(self._handler, C.c_void_p))
            self.atoms: dict[str, int] = {}
            self.fd = self.lib.XConnectionNumber(self.display)
            self.roots = tuple(self.lib.XRootWindow(self.display, screen)
                               for screen in range(self.lib.XScreenCount(self.display)))
            for root in self.roots:
                self.watch(root)
            self.lib.XFlush(self.display)
        except (OSError, AttributeError):
            self.close()
            raise KakaoError("x11_unavailable", "The local X11 library is unavailable") from None
        except BaseException:
            self.close()
            raise

    def _bind(self):
        pointer = C.c_void_p
        ulong = C.c_ulong
        bindings = {
            "XOpenDisplay": ([C.c_char_p], pointer),
            "XCloseDisplay": ([pointer], C.c_int),
            "XConnectionNumber": ([pointer], C.c_int),
            "XScreenCount": ([pointer], C.c_int),
            "XRootWindow": ([pointer, C.c_int], ulong),
            "XSelectInput": ([pointer, ulong, C.c_long], C.c_int),
            "XGetWindowAttributes": ([pointer, ulong, C.POINTER(_Attributes)], C.c_int),
            "XQueryTree": ([pointer, ulong, C.POINTER(ulong), C.POINTER(ulong),
                            C.POINTER(C.POINTER(ulong)), C.POINTER(C.c_uint)], C.c_int),
            "XInternAtom": ([pointer, C.c_char_p, C.c_int], ulong),
            "XGetWindowProperty": ([pointer, ulong, ulong, C.c_long, C.c_long, C.c_int, ulong,
                                    C.POINTER(ulong), C.POINTER(C.c_int), C.POINTER(ulong),
                                    C.POINTER(ulong), C.POINTER(pointer)], C.c_int),
            "XFree": ([pointer], C.c_int),
            "XPending": ([pointer], C.c_int),
            "XNextEvent": ([pointer, C.POINTER(_Event)], C.c_int),
            "XFlush": ([pointer], C.c_int),
            "XSync": ([pointer, C.c_int], C.c_int),
            "XSetErrorHandler": ([pointer], pointer),
        }
        for name, (args, result) in bindings.items():
            function = getattr(self.lib, name)
            function.argtypes, function.restype = args, result

    def atom(self, name):
        # only_if_exists avoids even creating atoms on the observed display.
        if not self.atoms.get(name):
            value = self.lib.XInternAtom(self.display, name.encode("ascii"), 1)
            if value:
                self.atoms[name] = value
            return value
        return self.atoms[name]

    def watch(self, window):
        self.lib.XSelectInput(self.display, window, _MASK)

    def attributes(self, window):
        result = _Attributes()
        return result if self.lib.XGetWindowAttributes(self.display, window, C.byref(result)) else None

    def tree(self, window, limit):
        root, parent, count = C.c_ulong(), C.c_ulong(), C.c_uint()
        children = C.POINTER(C.c_ulong)()
        try:
            ok = self.lib.XQueryTree(self.display, window, C.byref(root), C.byref(parent),
                                    C.byref(children), C.byref(count))
            return (parent.value, tuple(children[index] for index in range(min(count.value, limit)))) if ok else (0, ())
        finally:
            if children:
                self.lib.XFree(children)

    def children(self, window, limit):
        return self.tree(window, limit)[1]

    def toplevel(self, window):
        # A Kakao child control is not an independent popup. A WM frame may
        # intervene between the client and root, but an application window may not.
        for _ in range(_MAX_DEPTH):
            parent, _ = self.tree(window, 0)
            if parent in self.roots:
                return True
            if not parent or self.property(parent, "WM_CLASS", 31, 8, 64) is not None:
                return False
            window = parent
        return False

    def property(self, window, name, kind, fmt, limit):
        """None is absent, False is malformed/oversized; all buffers are freed."""
        atom = self.atom(name)
        if not atom:
            return None
        actual, size, count, remaining, data = C.c_ulong(), C.c_int(), C.c_ulong(), C.c_ulong(), C.c_void_p()
        try:
            status = self.lib.XGetWindowProperty(self.display, window, atom, 0, (limit * fmt + 31) // 32,
                                                0, 0, C.byref(actual), C.byref(size), C.byref(count),
                                                C.byref(remaining), C.byref(data))
            if status:
                return False
            if not actual.value:
                return None
            if actual.value != kind or size.value != fmt or remaining.value or count.value > limit:
                return False
            if not count.value:
                return b"" if fmt == 8 else ()
            if not data.value:
                return False
            if fmt == 8:
                return C.string_at(data, count.value)
            values = C.cast(data, C.POINTER(C.c_ulong))
            return tuple(int(values[index]) for index in range(count.value))
        finally:
            if data.value:
                self.lib.XFree(data)

    def info(self, window):
        attr = self.attributes(window)
        if attr is None:
            return None
        raw = self.property(window, "WM_CLASS", 31, 8, 64)
        wm_class = tuple(part.lower() for part in raw[:-1].split(b"\0")) if raw and raw[-1:] == b"\0" else ()
        base = dict(width=attr.width, height=attr.height, viewable=attr.map_state == 2,
                    input_output=attr.window_class == 1, override=bool(attr.override_redirect), wm_class=wm_class)
        if wm_class != _CLASS:
            # Any nonempty WM_CLASS ends frame discovery, including malformed
            # classes, so application child controls are never popup candidates.
            return _Window(**base), raw is not None
        pid = self.property(window, "_NET_WM_PID", 6, 32, 1)
        types = self.property(window, "_NET_WM_WINDOW_TYPE", 4, 32, 16)
        state = self.property(window, "_NET_WM_STATE", 4, 32, 16)
        legacy = self.property(window, "WM_STATE", self.atom("WM_STATE"), 32, 2)
        known = {self.atom("_NET_WM_WINDOW_TYPE_" + name): name for name in _TYPES}
        kinds = frozenset(known.get(atom, "UNKNOWN") for atom in (types or ()))
        return _Window(**base, pid=pid[0] if pid else 0, types=kinds,
                       hidden=self.atom("_NET_WM_STATE_HIDDEN") in (state or ()),
                       modal=self.atom("_NET_WM_STATE_MODAL") in (state or ()),
                       withdrawn=bool(legacy and legacy[0] != 1),
                       metadata_ok=all(value is not False for value in (pid, types, state, legacy))), True

    def pending(self):
        return self.lib.XPending(self.display)

    def next_event(self):
        event = _Event()
        self.lib.XNextEvent(self.display, C.byref(event))
        return event

    def wait(self, timeout):
        self.lib.XFlush(self.display)
        try:
            select.select([self.fd], [], [], timeout)
        except InterruptedError:
            pass
        except (OSError, ValueError):
            raise KakaoError("x11_unavailable", "The local X11 connection is unavailable") from None

    def close(self):
        try:
            if self.display:
                # Flush outstanding BadWindow errors while our handler is alive.
                self.lib.XSync(self.display, 0)
                self.lib.XCloseDisplay(self.display)
                self.display = None
            if self._handler:
                current = self.lib.XSetErrorHandler(self._previous)
                if current != C.cast(self._handler, C.c_void_p).value:
                    self.lib.XSetErrorHandler(current)  # Preserve a handler installed by somebody else.
                self._handler = None
        finally:
            if self._locked:
                self._locked = False
                _ACTIVE.release()


class _Watch:
    def __init__(self, x, deadline):
        self.x, self.deadline = x, deadline
        self.watched: set[int] = set(x.roots)
        self.visible: set[int] = set()
        self.eligible: set[int] = set()
        self.emitted: set[int] = set()

    def scan(self, window, *, new=False):
        stack = [(window, 0)]
        visited = set()
        while stack and time.monotonic() < self.deadline:
            current, depth = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            if current not in self.watched:
                if len(self.watched) >= _MAX_WINDOWS:
                    continue  # Fail closed when the bounded subscription table is full.
                self.watched.add(current)
                self.x.watch(current)
            result = self.x.info(current)
            if result is None:
                continue
            info, has_class = result
            if info.viewable:
                if new and current not in self.visible:
                    self.eligible.add(current)
                self.visible.add(current)
            else:
                self.hide(current)
            if new and current in self.eligible and current not in self.emitted and _candidate(info):
                if self.x.toplevel(current) and _process_is_kakao(info.pid):
                    self.emitted.add(current)
                    yield {"kind": "popup", "key": uuid.uuid4().hex,
                           "width": info.width, "height": info.height}
            if not has_class and depth < _MAX_DEPTH:
                room = max(0, _MAX_WINDOWS - len(visited) - len(stack))
                stack.extend((child, depth + 1) for child in self.x.children(current, room))

    def hide(self, window):
        self.visible.discard(window)
        self.eligible.discard(window)
        self.emitted.discard(window)

    def handle(self, event):
        if event.structure.send_event:
            return  # Never trust XSendEvent as evidence of a server map/unmap.
        if event.type == 28:  # PropertyNotify: names are never fetched.
            window = event.property.window
            if window not in self.eligible:
                return
            allowed = ("WM_CLASS", "_NET_WM_PID", "_NET_WM_WINDOW_TYPE", "_NET_WM_STATE", "WM_STATE")
            if event.property.atom not in {self.x.atom(name) for name in allowed}:
                return
        else:
            window = event.structure.window
        if event.type == 17:  # DestroyNotify
            self.hide(window)
            self.watched.discard(window)
        elif event.type == 18:  # UnmapNotify; stale WM reparenting events are common.
            attributes = self.x.attributes(window)
            if attributes is None or attributes.map_state != 2:
                self.hide(window)
                yield from self.scan(window)  # Clear descendants made unviewable by a WM frame.
        elif event.type in (16, 19, 21):  # Create, Map, Reparent; walk new WM frames too.
            yield from self.scan(window, new=True)
        elif event.type in (22, 28) and window in self.eligible:  # Configure or metadata arriving after map.
            yield from self.scan(window, new=True)


def events(*, duration=None, preview=False):
    """Yield status and new popup candidates until duration (monotonic seconds).

    None listens indefinitely; zero yields the initial status only. Closing the
    generator tears down the private display connection and restores Xlib's
    error handler. Preview fails closed before opening any display. Process
    presence is sampled once a second, including when the application is absent.
    """
    if preview:
        raise KakaoError("unsupported_preview", "X11 popup observation cannot provide preview content")
    if duration is not None:
        try:
            valid = (not isinstance(duration, bool) and isinstance(duration, (int, float))
                     and duration >= 0 and math.isfinite(duration))
        except OverflowError:
            valid = False
        if not valid:
            raise KakaoError("invalid_args", "Duration must be a finite nonnegative number")
    started = time.monotonic()
    deadline = math.inf if duration is None else started + duration
    x = _X11()
    try:
        watch = _Watch(x, deadline)
        for root in x.roots:
            for _ in watch.scan(root):
                pass
        running = _running()
        last_status = time.monotonic()
        next_process = last_status + _PROCESS_INTERVAL
        yield {"kind": "status", "running": running}
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_process:
                current = _running()
                next_process = now + _PROCESS_INTERVAL
                if current != running or now - last_status >= _HEARTBEAT:
                    running, last_status = current, now
                    yield {"kind": "status", "running": running}
                    continue
            for _ in range(_BATCH):
                if time.monotonic() >= min(deadline, next_process) or not x.pending():
                    break
                yield from watch.handle(x.next_event())
            timeout = max(0.0, min(deadline, next_process) - time.monotonic())
            if timeout and not x.pending():
                x.wait(timeout)
    finally:
        x.close()
