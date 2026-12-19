"""One generic password in the local macOS Keychain and direct Accessibility login form actions."""
import ctypes
import functools
from contextlib import contextmanager
from ctypes import POINTER, byref, c_uint32, c_void_p as P

from . import ax, macos
from ..errors import KakaoError

SERVICE = "agent-kakao/KakaoTalk"
NOT_FOUND, DUPLICATE = -25300, -25299


@functools.cache
def _security():
    sec = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
    sec.SecItemAdd.argtypes = [P, POINTER(P)]
    sec.SecItemCopyMatching.argtypes = [P, POINTER(P)]
    sec.SecItemUpdate.argtypes = [P, P]
    sec.SecItemDelete.argtypes = [P]
    sec.SecCodeCopyGuestWithAttributes.argtypes = [P, P, c_uint32, POINTER(P)]
    sec.SecRequirementCreateWithString.argtypes = [P, c_uint32, POINTER(P)]
    sec.SecCodeCheckValidity.argtypes = [P, c_uint32, P]
    sec.SecCodeCopySigningInformation.argtypes = [P, c_uint32, POINTER(P)]
    cf = ax._lib().CF
    cf.CFDataGetTypeID.argtypes, cf.CFDataGetTypeID.restype = [], ctypes.c_ulong
    cf.CFDataGetLength.argtypes, cf.CFDataGetLength.restype = [P], ctypes.c_long
    cf.CFDataGetBytePtr.argtypes, cf.CFDataGetBytePtr.restype = [P], P
    cf.CFDictionaryGetValue.argtypes, cf.CFDictionaryGetValue.restype = [P, P], P
    return sec


def _key(name):
    return ax._py(P.in_dll(_security(), name).value)


@contextmanager
def _cf(value):
    ref = ax._cf(value)
    try:
        yield ref
    finally:
        ax._release(ref)


def _query():
    # File-based user keychain. Do not opt into iCloud Keychain synchronization.
    return {_key("kSecClass"): _key("kSecClassGenericPassword"), _key("kSecAttrService"): SERVICE,
            _key("kSecAttrAccount"): "local"}


def save(data):
    sec = _security()
    query, values = _query(), {_key("kSecValueData"): data}
    with _cf({**query, **values}) as item:
        status = sec.SecItemAdd(item, None)
    if status == DUPLICATE:
        with _cf(query) as match, _cf(values) as change:
            status = sec.SecItemUpdate(match, change)
    if status:
        raise KakaoError("credential_store")


def read():
    sec, cf, result = _security(), ax._lib().CF, P()
    with _cf({**_query(), _key("kSecReturnData"): True}) as query:
        status = sec.SecItemCopyMatching(query, byref(result))
    if status == NOT_FOUND:
        return None
    if status or not result:
        raise KakaoError("credential_store")
    try:
        if cf.CFGetTypeID(result) != cf.CFDataGetTypeID() or not cf.CFDataGetLength(result):
            raise KakaoError("credential_store")
        return ctypes.string_at(cf.CFDataGetBytePtr(result), cf.CFDataGetLength(result))
    finally:
        ax._release(result)


def forget():
    with _cf(_query()) as query:
        status = _security().SecItemDelete(query)
    if status not in (0, NOT_FOUND):
        raise KakaoError("credential_store")
    return status == 0


def verified(pid):
    """Check the running process itself. An app with a copied bundle id must never get the password."""
    sec, code, req, info = _security(), P(), P(), P()
    try:
        with _cf({_key("kSecGuestAttributePid"): pid}) as guest:
            if sec.SecCodeCopyGuestWithAttributes(None, guest, 0, byref(code)):
                return False
        with _cf(f'anchor apple generic and identifier "{macos.BUNDLE}"') as rule:
            if sec.SecRequirementCreateWithString(rule, 0, byref(req)):
                return False
        if sec.SecCodeCheckValidity(code, 0, req) or sec.SecCodeCopySigningInformation(code, 2, byref(info)):
            return False
        team = ax._lib().CF.CFDictionaryGetValue(info, P.in_dll(sec, "kSecCodeInfoTeamIdentifier"))
        return ax._py(team) == macos.TEAM_ID
    finally:
        for ref in (info, req, code):
            ax._release(ref)


def find_form():
    # The normal MacOS constructor deliberately refuses signed-out sessions.
    if ax.screen_locked():
        raise KakaoError("screen_locked")
    if not ax.trusted():
        raise KakaoError("no_accessibility")
    pid = ax.pid_of(macos.BUNDLE)
    if not pid:
        return None
    app = ax.Element.app(pid)
    windows = macos.MacOS._windows(app)
    main = [w for w in windows if macos._str(w, "AXIdentifier") == macos.MAIN_ID]
    if len(main) != 1 or main[0].title not in (macos.SIGNED_OUT_TITLE, "Log In", "Login"):
        return None
    window = main[0]
    if (window.pid != pid or app.attr("AXHidden") or window.attr("AXMinimized")
            or any(w.attr("AXModal") or macos._str(w, "AXSubrole") in macos.MODAL_SUBROLES for w in windows)):
        return None
    fields = []
    for el in macos._walk(window, limit=10):
        role = el.role
        if role in ("AXSheet", "AXPopover", "AXTextArea"):
            return None
        if role == "AXTextField":
            fields.append(el)
    secure = [el for el in fields if macos._str(el, "AXSubrole") == "AXSecureTextField"]
    if (len(fields) != 2 or len(secure) != 1 or
            not all(el.pid == pid and el.attr("AXEnabled") and el.settable("AXValue") for el in fields)):
        return None
    return pid, window, next(el for el in fields if el != secure[0]), secure[0]


def account(field):
    return field.attr("AXValue")


def write(field, value):
    field.set("AXValue", value)


def login_button(form):
    pid, window, _, _ = form
    labels = ("로그인", "Log In", "Log in", "Login")
    buttons = [el for el in macos._walk(window, limit=10) if el.role == "AXButton"
               and (macos._str(el, "AXTitle") in labels or macos._str(el, "AXDescription") in labels)]
    if len(buttons) == 1 and buttons[0].pid == pid and buttons[0].attr("AXEnabled") and "AXPress" in buttons[0].actions():
        return buttons[0]


def press(button):
    button.perform("AXPress")
