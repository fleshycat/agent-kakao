"""Credential Manager and targeted writes to the signed KakaoTalk for Windows login window."""
import ctypes
import functools
import ntpath
import re
from ctypes import wintypes as w

from . import windows
from ..errors import KakaoError

TARGET = "agent-kakao/KakaoTalk"
GENERIC, LOCAL_MACHINE, NOT_FOUND = 1, 2, 1168
LOGIN_CLASSES = ("EVA_Window", windows.CHAT_CLASS)  # the first one in 26.10
GWL_STYLE, ES_PASSWORD, ES_MULTILINE, ES_READONLY = -16, 0x20, 0x04, 0x800


class Credential(ctypes.Structure):
    _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
                ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD), ("CredentialBlob", w.LPVOID),
                ("Persist", w.DWORD), ("AttributeCount", w.DWORD), ("Attributes", w.LPVOID),
                ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR)]


@functools.cache
def _vault():
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.CredWriteW.argtypes = [ctypes.POINTER(Credential), w.DWORD]
    api.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
    api.CredDeleteW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD]
    api.CredFree.argtypes = [w.LPVOID]
    api.CredFree.restype = None
    return api


def save(data):
    buf = ctypes.create_string_buffer(data)
    item = Credential(Type=GENERIC, TargetName=TARGET, Persist=LOCAL_MACHINE, CredentialBlobSize=len(data),
                      CredentialBlob=ctypes.addressof(buf))
    try:
        if not _vault().CredWriteW(ctypes.byref(item), 0):
            raise KakaoError("credential_store")
    finally:
        ctypes.memset(buf, 0, ctypes.sizeof(buf))


def read():
    item = ctypes.POINTER(Credential)()
    if not _vault().CredReadW(TARGET, GENERIC, 0, ctypes.byref(item)):
        if ctypes.get_last_error() == NOT_FOUND:
            return None
        raise KakaoError("credential_store")
    try:
        blob, size = item.contents.CredentialBlob, item.contents.CredentialBlobSize
        if not blob or not size:
            raise KakaoError("credential_store")
        return ctypes.string_at(blob, size)
    finally:
        _vault().CredFree(item)


def forget():
    if _vault().CredDeleteW(TARGET, GENERIC, 0):
        return True
    if ctypes.get_last_error() == NOT_FOUND:
        return False
    raise KakaoError("credential_store")


@functools.cache
def _win():
    win = windows.Win32()
    win.u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
    win.u.IsWindowEnabled.argtypes = [w.HWND]
    return win


def verified(pid):
    path = _win().process_exe(pid)
    if not path or ntpath.basename(path).lower() != "kakaotalk.exe":
        return False
    status, subject = windows.signer(path)
    return status == "Valid" and bool(re.search(r"(?:^|,\s*)O=Kakao Corp\.(?:,|$)", subject))


def find_form():
    win = _win()
    if win.locked():
        raise KakaoError("screen_locked")
    handles = []
    win.u.EnumWindows(win.enum_proc(lambda h, _: handles.append(h) or True), 0)
    forms = []
    for h in handles:
        if (not win.u.IsWindowVisible(h) or win.u.IsIconic(h) or not win.u.IsWindowEnabled(h)
                or win._text(win.u.GetClassNameW, h) not in LOGIN_CLASSES
                or win._text(win.u.GetWindowTextW, h) not in windows.MAIN_TITLES + ("로그인", "Log In", "Login")):
            continue
        pid = win.window_pid(h)
        children = {c: win._text(win.u.GetClassNameW, c) for c in win._children(h)}
        visible = {c: cls for c, cls in children.items() if win.u.IsWindowVisible(c)}
        if not pid or windows.LIST_CLASS in visible.values() or windows.EDIT_CLASS in visible.values():
            continue  # chat list or room, including a room named KakaoTalk
        # An empty box is hidden until it gets the focus: KakaoTalk draws its hint instead. So one may be hidden here,
        # but only right under the login window, never deep in another one.
        edits = [c for c, cls in children.items() if cls == "Edit" and win.u.GetParent(c) == h]
        if len(edits) != 2 or not any(c in visible for c in edits) or not all(win.u.IsWindowEnabled(c) and win.window_pid(c) == pid for c in edits):
            continue
        styles = {c: win.u.GetWindowLongW(c, GWL_STYLE) for c in edits}
        if any(not s or s & (ES_MULTILINE | ES_READONLY) for s in styles.values()):
            continue
        secure = [c for c, style in styles.items() if style & ES_PASSWORD]
        if len(secure) == 1:
            account_field = next(c for c in edits if c != secure[0])
            forms.append((pid, h, account_field, secure[0]))
    if len(forms) > 1:
        raise KakaoError("login_unavailable")
    return forms[0] if forms else None


def account(field):
    return _win()._input_text(field)


def write(field, value):
    win = _win()
    buf = ctypes.create_unicode_buffer(value)
    try:
        if not win._send(field, win.WM_SETTEXT, 0, ctypes.addressof(buf)):
            raise KakaoError("login_failed")
    finally:
        ctypes.memset(buf, 0, ctypes.sizeof(buf))


def login_button(form):
    """The login button, or the password box when KakaoTalk draws the button itself, as 26.10 does: then there is no
    control to click and press() sends Enter to the box."""
    win = _win()
    pid, window, _, password = form
    native = [h for h in win._children(window)
              if win.u.IsWindowVisible(h) and win._text(win.u.GetClassNameW, h) == "Button"]
    if not native:
        return password
    labels = ("로그인", "Log In", "Log in", "Login")
    buttons = [h for h in native if win.window_pid(h) == pid and win._control_text(h) in labels]
    if len(buttons) == 1 and win.u.IsWindowEnabled(buttons[0]):
        return buttons[0]


def press(button):
    win = _win()
    if win._text(win.u.GetClassNameW, button) != "Edit":
        win._send(button, 0x00F5, 0, 0)  # BM_CLICK, only to the verified button
        return
    for message, flags in ((win.WM_KEYDOWN, 1), (win.WM_KEYUP, 1 | 0xC0000000)):
        if not win.u.PostMessageW(button, message, win.VK_RETURN, flags):
            raise KakaoError("login_failed")
