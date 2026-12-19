"""Local CLI only. No credentials in arguments, configuration, bridge state or command results."""
import getpass
import sys
import warnings

from .errors import KakaoError

ACTIONS = ("save", "fill", "wait", "forget")
ERRORS = {
    "unsupported_platform": "login autofill requires Windows or macOS",
    "terminal_required": "run login save in a terminal that can hide the password, or pipe two lines to login save --stdin",
    "login_cancelled": "login command cancelled",
    "invalid_credentials": "enter a nonempty account and password without control characters",
    "credentials_missing": "run agent-kakao login save in a private terminal first",
    "credential_store": "could not access the local credential store",
    "login_unavailable": "open the KakaoTalk account and password form and check that the fields are editable",
    "login_untrusted": "could not verify KakaoTalk's signature",
    "login_changed": "the login form changed, check KakaoTalk",
    "login_button_unavailable": "filled the form but could not identify one enabled login button, finish in KakaoTalk",
    "login_submit_unknown": "the login press could not be confirmed, check KakaoTalk before trying again",
    "login_failed": "could not fill the login form, check KakaoTalk",
    "screen_locked": "unlock the desktop before using login autofill",
    "no_accessibility": "grant Accessibility to the terminal running agent-kakao",
    "busy": "another agent-kakao command is using KakaoTalk",
}


def _backend():
    if sys.platform == "win32":
        from .backends import winlogin
        return winlogin
    if sys.platform == "darwin":
        from .backends import maclogin
        return maclogin
    raise KakaoError("unsupported_platform")


def _validate(account, password):
    if not account.strip() or not password or any(ord(c) < 32 or ord(c) == 127 for c in account + password):
        raise KakaoError("invalid_credentials")


def _interactive():
    if not sys.stdin.isatty():
        return False
    if sys.platform != "win32":
        return True
    from .backends.windows import is_console
    return is_console(sys.stdin)


def _prompt():
    if not _interactive():
        raise KakaoError("terminal_required")
    with warnings.catch_warnings():
        # getpass normally warns and falls back to echoing the input on a broken terminal.
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            # On stderr, so that stdout holds only the result.
            print("Kakao account: ", end="", file=sys.stderr, flush=True)
            account = input().strip()
            password = getpass.getpass("Kakao password (hidden): ")
        except (getpass.GetPassWarning, OSError):
            raise KakaoError("terminal_required") from None
    _validate(account, password)
    # Store both values in the secret payload, never in the searchable account metadata.
    return (account + "\0" + password).encode("utf-8")


def _piped():
    """login save --stdin: the account on the first line and the password on the second, for a script, a password
    manager or an agent. Never arguments, which other programs can list."""
    # A pipe: the console code page would garble a password that is not ASCII. PowerShell 5 and some editors put a
    # byte-order mark first, which would become an invisible part of the account.
    sys.stdin.reconfigure(encoding="utf-8-sig")
    try:
        account, _, password = sys.stdin.read().partition("\n")
    except UnicodeDecodeError:
        raise KakaoError("invalid_credentials") from None
    account, password = account.strip(), password.removesuffix("\n").removesuffix("\r")
    _validate(account, password)
    return (account + "\0" + password).encode("utf-8")


def _fill(backend, form, submit):
    pid, _, user_field, password_field = form
    if not backend.verified(pid):
        raise KakaoError("login_untrusted")
    # The signature check may take several seconds. Do not open the vault for a vanished form.
    if backend.find_form() != form:
        raise KakaoError("login_changed")
    data = backend.read()
    if data is None:
        raise KakaoError("credentials_missing")
    # Python strings cannot be wiped; the two values live until this process exits, right after the fill.
    account, _, password = data.decode("utf-8").partition("\0")
    _validate(account, password)
    # Unlocking the vault or changing the account can also replace the login form.
    if backend.find_form() != form:
        raise KakaoError("login_changed")
    if backend.account(user_field) != account:
        backend.write(user_field, account)
    if backend.find_form() != form or backend.account(user_field) != account:
        raise KakaoError("login_changed")
    backend.write(password_field, password)
    if submit:
        button = backend.login_button(form)
        if backend.find_form() != form or backend.account(user_field) != account:
            raise KakaoError("login_changed")
        if not button or backend.login_button(form) != button:
            raise KakaoError("login_button_unavailable")
        try:
            backend.press(button)
        except (KeyboardInterrupt, Exception):
            # A timeout can mean the press succeeded. Never try it a second time.
            raise KakaoError("login_submit_unknown") from None
    return {"filled": True, "submitted": submit, "signed_in": None}


def run(bridge, action, submit=False, stdin=False):
    """Wait only before accessing the vault. Never retry a write or hold the UI lock between polls."""
    error = "credential_store"
    try:
        backend = _backend()
        if action == "save":
            # At a terminal the hidden prompt is used even with --stdin: typed lines would show the password.
            backend.save(_piped() if stdin and not _interactive() else _prompt())
            return {"saved": True}
        if action == "forget":
            return {"removed": backend.forget()}
        error = "login_failed"
        while True:
            with bridge.lock():
                form = backend.find_form()
                if form is not None:
                    return _fill(backend, form, submit)
            if action != "wait":
                raise KakaoError("login_unavailable")
            bridge.sleep(5)
    except (KeyboardInterrupt, EOFError):
        error = "login_cancelled"
    except KakaoError as exc:
        if exc.code in ERRORS:
            error = exc.code
    except Exception:
        # Even a codec error or an OS exception can contain the submitted text.
        pass
    raise KakaoError(error, ERRORS[error])
