"""Local login CLI, fake credential stores and synthetic forms. Never touches a user's vault or KakaoTalk."""
import contextlib
import ctypes
import getpass
import io
import json
import os
import sys
import tempfile
import warnings
from unittest.mock import Mock, call, patch

from fakes import capture, code, room, run_all
from winfakes import Wnd, make
from agent_kakao import cli, login
from agent_kakao.backends import ax, maclogin, macos, windows, winlogin
from agent_kakao.errors import KakaoError

USER, PASSWORD = "example-account@example.invalid", " fake 비번! "
BLOB = (USER + "\0" + PASSWORD).encode()
FORM = (123, 1, 2, 3)


def backend():
    mock = Mock()
    mock.find_form.return_value = FORM
    mock.verified.return_value = True
    mock.read.return_value = BLOB
    mock.account.side_effect = lambda _: USER if mock.write.called else ""
    mock.login_button.return_value = 4
    return mock


def command(c, api, *args, terminal=True, stdin=""):
    stderr = io.StringIO()
    with (contextlib.redirect_stderr(stderr), patch.object(cli, "Bridge", return_value=c.b),
          patch.object(login, "_backend", return_value=api),
          patch.object(login, "_interactive", return_value=terminal and args[:1] != ("save",))):
        rc, text = capture(lambda: cli.main(["login", *args]), stdin)
    output = text + stderr.getvalue()
    assert USER not in output and PASSWORD not in output
    for file in c.tmp.rglob("*"):
        if file.is_file():
            data = file.read_bytes()
            assert USER.encode() not in data and PASSWORD.encode() not in data
    envelope = json.loads(text)
    assert (rc == 0) == envelope["ok"] and envelope["command"] == "login"
    return envelope["data"] if rc == 0 else envelope["error"]


def test_save_requires_hidden_prompts_and_never_echoes_bad_arguments():
    api = backend()
    with room({}) as c:
        assert command(c, api, "save")["code"] == "terminal_required"
        for args in [("save", USER, PASSWORD), ("save", "--password", PASSWORD), (USER,), ("forget", "--submit"),
                     ("save", "--submit"), ("fill", "--sub")]:
            assert command(c, api, *args)["code"] == "invalid_args"
        assert not api.mock_calls
        # NUL is a tty to isatty() on Windows, but nobody can type into it.
        with (patch.object(sys, "platform", "win32"), patch.object(sys.stdin, "isatty", return_value=True),
              patch.object(windows, "is_console", return_value=False), patch("builtins.input") as shown,
              patch.object(getpass, "getpass") as hidden):
            assert code(login._prompt) == "terminal_required" and not shown.called and not hidden.called
        with patch.object(login, "_interactive", return_value=True):
            def insecure(prompt):
                warnings.warn(USER + PASSWORD, getpass.GetPassWarning)
                raise AssertionError("echo fallback reached")
            def prompt(account, hidden, call=login._prompt):
                with (patch("builtins.input", return_value=account), patch.object(getpass, "getpass", hidden),
                      contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err):
                    result = call()
                assert not out.getvalue() and err.getvalue() == "Kakao account: "  # stdout is for the result only
                return result

            def refused(account, hidden):
                return prompt(account, hidden, lambda: code(login._prompt))

            assert refused(USER, insecure) == "terminal_required"
            for account, password in [(USER, ""), ("", PASSWORD), (USER, "x\x00y"), ("x\ny", PASSWORD)]:
                assert refused(account, Mock(return_value=password)) == "invalid_credentials"
            hidden = Mock(return_value=PASSWORD)
            assert prompt(f" {USER} ", hidden) == BLOB
            hidden.assert_called_once()  # the password, never the account
        with patch.object(login, "_prompt", return_value=BLOB):
            assert command(c, api, "save") == {"saved": True}
            api.save.assert_called_once_with(BLOB)
            api.save.side_effect = ValueError(USER + PASSWORD)
            assert command(c, api, "save")["code"] == "credential_store"
        api.forget.return_value = True
        assert command(c, api, "forget") == {"removed": True}
        assert not api.read.called and not api.find_form.called


def test_fill_and_wait_run_without_a_terminal_but_save_does_not():
    """An agent or a scheduled task may fill and submit; only typing the account needs a person's terminal."""
    with room({}) as c:
        for args in [("fill",), ("fill", "--submit"), ("wait", "--submit")]:
            assert command(c, backend(), *args, terminal=False)["filled"]
        api = backend()
        assert command(c, api, "save", terminal=False)["code"] == "terminal_required" and not api.mock_calls


def test_save_from_stdin_takes_two_lines_and_never_arguments():
    with room({}) as c:
        for piped in (f"{USER}\n{PASSWORD}", f" {USER} \r\n{PASSWORD}\r\n", f"{USER}\n{PASSWORD}\n",
                      f"\ufeff{USER}\n{PASSWORD}\n"):  # the last one as PowerShell 5 pipes it
            api = backend()
            assert command(c, api, "save", "--stdin", stdin=piped) == {"saved": True}
            api.save.assert_called_once_with(BLOB)  # the password keeps its own spaces
        api = backend()
        for piped in ("", USER, f"{USER}\n", f"\n{PASSWORD}", f"{USER}\n{PASSWORD}\nmore"):
            assert command(c, api, "save", "--stdin", stdin=piped)["code"] == "invalid_credentials"
        with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"account\n\xff\xfe\n"))):
            assert code(login._piped) == "invalid_credentials", "not UTF-8"
        with (patch.object(login, "_interactive", return_value=True), patch.object(login, "_backend", return_value=api),
              patch.object(login, "_prompt", return_value=BLOB) as hidden, patch.object(login, "_piped") as shown):
            assert login.run(c.b, "save", stdin=True) == {"saved": True}
            hidden.assert_called_once()  # at a terminal the password is never typed in the open
            assert not shown.called
        api = backend()
        for args in [("fill", "--stdin"), ("forget", "--stdin"), ("save", "--stdin", PASSWORD)]:
            assert command(c, api, *args, stdin=f"{USER}\n{PASSWORD}")["code"] == "invalid_args"
        assert not api.mock_calls


def test_keychain_round_trip_on_a_macos_ci_runner():
    """The real Security framework, under a throwaway service name. Only on CI: a developer's keychain is left alone."""
    if sys.platform != "darwin" or not os.environ.get("GITHUB_ACTIONS"):
        return
    with patch.object(maclogin, "SERVICE", f"agent-kakao/test-{os.getpid()}"):
        try:
            assert maclogin.read() is None and not maclogin.forget()
            maclogin.save(BLOB)
            assert maclogin.read() == BLOB
            maclogin.save(BLOB + b"2")  # a second save replaces the entry
            assert maclogin.read() == BLOB + b"2"
        finally:
            removed = maclogin.forget()
        assert removed and maclogin.read() is None


def test_no_mcp_entry_or_implicit_login():
    with room({}) as c, patch.object(login, "_backend") as pick:
        requests = [{"id": 1, "method": "tools/list"},
                    {"id": 2, "method": "tools/call", "params": {"name": "kakao_login", "arguments": {"submit": True}}},
                    {"id": 3, "method": "tools/call", "params": {"name": "kakao_status", "arguments": {"submit": True}}}]
        _, output = capture(lambda: cli.serve_mcp(c.b), "".join(json.dumps(r) + "\n" for r in requests))
        listed, refused, status = map(json.loads, output.splitlines())
        assert all("login" not in t["name"] for t in listed["result"]["tools"])
        assert refused["error"]["code"] == -32602 and not status["result"]["isError"]
        pick.assert_not_called()


def test_fill_wait_and_explicit_single_press():
    with room({}) as c:
        api = backend()
        assert command(c, api, "fill") == {"filled": True, "submitted": False, "signed_in": None}
        assert api.write.call_args_list == [call(2, USER), call(3, PASSWORD)]
        assert not api.press.called and not api.login_button.called
        api = backend()
        api.find_form.side_effect = [None, FORM, FORM, FORM, FORM, FORM]
        def sleep(seconds):
            assert seconds == 5 and not c.b._lock_depth and not api.read.called
        c.b.sleep = Mock(side_effect=sleep)
        def press(button):
            assert c.b._lock_depth == 1
        api.press.side_effect = press
        assert command(c, api, "wait", "--submit") == {"filled": True, "submitted": True, "signed_in": None}
        c.b.sleep.assert_called_once()
        api.read.assert_called_once()
        api.press.assert_called_once_with(4)
        api = backend()
        api.press.side_effect = TimeoutError(PASSWORD)
        err = command(c, api, "wait", "--submit")
        assert (err["code"], err["retry"]) == ("login_submit_unknown", "no")
        api.press.assert_called_once()
        api = backend()
        api.login_button.return_value = None
        assert command(c, api, "fill", "--submit")["code"] == "login_button_unavailable"
        assert not api.press.called


def test_no_vault_before_a_verified_form_and_no_writes_after_changes():
    with room({}) as c:
        api = backend()
        api.find_form.return_value = None
        assert command(c, api, "fill")["code"] == "login_unavailable"
        api.find_form.return_value, api.verified.return_value = FORM, False
        assert command(c, api, "fill", "--submit")["code"] == "login_untrusted"
        api.read.assert_not_called()
        for blob, error in [(None, "credentials_missing"), (b"broken", "invalid_credentials"), (b"\xff", "login_failed")]:
            api = backend()
            api.read.return_value = blob
            assert command(c, api, "fill", "--submit")["code"] == error
            assert not api.write.called and not api.press.called
        for step in (1, 2, 3, 4):
            api = backend()
            api.find_form.side_effect = [FORM] * step + [(123, 1, 2, 999)]
            assert command(c, api, "fill", "--submit")["code"] == "login_changed"
            assert api.read.call_count == int(step > 1)
            assert api.write.call_count == max(0, step - 2) and not api.press.called
        api = backend()
        api.account.side_effect = lambda _: "a different account"
        assert command(c, api, "fill", "--submit")["code"] == "login_changed"
        api.write.assert_called_once_with(2, USER)
        api = backend()
        api.write.side_effect = [None, KakaoError("login_failed", USER + PASSWORD)]
        assert command(c, api, "wait", "--submit")["code"] == "login_failed"
        assert api.write.call_count == 2 and not api.press.called


def test_wincred_stores_both_values_in_one_local_secret_and_frees_reads():
    api = Mock()
    def save(item, flags):
        cred = item._obj
        assert cred.TargetName == winlogin.TARGET and not cred.UserName
        assert cred.Type == 1 and cred.Persist == 2 and flags == 0
        assert ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize) == BLOB
        return True

    buf = ctypes.create_string_buffer(BLOB)
    item = winlogin.Credential(CredentialBlobSize=len(BLOB), CredentialBlob=ctypes.addressof(buf))
    def read(target, kind, flags, out):
        assert (target, kind, flags) == (winlogin.TARGET, 1, 0)
        ctypes.cast(out, ctypes.POINTER(ctypes.POINTER(winlogin.Credential)))[0] = ctypes.pointer(item)
        return True

    api.CredWriteW.side_effect, api.CredReadW.side_effect = save, read
    with (patch.object(winlogin, "_vault", return_value=api),
          patch.object(ctypes, "get_last_error", create=True, return_value=winlogin.NOT_FOUND) as last):
        winlogin.save(BLOB)
        assert winlogin.read() == BLOB
        api.CredFree.assert_called_once()
        assert winlogin.forget()
        api.CredDeleteW.assert_called_once_with(winlogin.TARGET, 1, 0)
        api.CredReadW.side_effect = None
        api.CredReadW.return_value = api.CredDeleteW.return_value = False
        assert winlogin.read() is None and not winlogin.forget()
        last.return_value = 5
        assert code(winlogin.read) == code(winlogin.forget) == "credential_store"


def test_keychain_add_update_read_and_forget_use_only_the_local_entry():
    api, lib = Mock(), Mock()
    api.SecItemAdd.side_effect = [0, maclogin.DUPLICATE]
    api.SecItemUpdate.return_value = 0
    api.SecItemDelete.side_effect = [0, maclogin.NOT_FOUND, -1]
    buf = ctypes.create_string_buffer(BLOB)
    lib.CF.CFDataGetBytePtr.return_value = ctypes.addressof(buf)
    lib.CF.CFDataGetLength.return_value = len(BLOB)
    lib.CF.CFDataGetTypeID.return_value = lib.CF.CFGetTypeID.return_value = 6
    def read(query, result):
        assert query == {**match, "kSecReturnData": True}
        result._obj.value = 10
        return 0

    match = {"kSecClass": "kSecClassGenericPassword", "kSecAttrService": maclogin.SERVICE, "kSecAttrAccount": "local"}
    api.SecItemCopyMatching.side_effect = read
    with (patch.object(maclogin, "_key", lambda name: name), patch.object(maclogin, "_cf", contextlib.nullcontext),
          patch.object(maclogin, "_security", return_value=api), patch.object(ax, "_lib", return_value=lib),
          patch.object(ax, "_release") as release):
        maclogin.save(BLOB)
        api.SecItemAdd.assert_called_once_with({**match, "kSecValueData": BLOB}, None)
        maclogin.save(BLOB + b"x")
        api.SecItemUpdate.assert_called_once_with(match, {"kSecValueData": BLOB + b"x"})
        assert maclogin.read() == BLOB
        release.assert_called_once()
        api.SecItemCopyMatching.side_effect = [maclogin.NOT_FOUND, -1]
        assert maclogin.read() is None and code(maclogin.read) == "credential_store"
        assert maclogin.forget() and not maclogin.forget() and code(maclogin.forget) == "credential_store"
        api.SecItemDelete.assert_called_with(match)


def test_native_bindings_without_accessing_a_real_vault():
    if sys.platform == "darwin":
        maclogin._security()
        cf = ax._lib().CF
        with maclogin._cf(BLOB) as value:
            assert cf.CFGetTypeID(value) == cf.CFDataGetTypeID()
            assert ctypes.string_at(cf.CFDataGetBytePtr(value), cf.CFDataGetLength(value)) == BLOB
        assert maclogin.SERVICE in maclogin._query().values()
        assert not maclogin.verified(os.getpid())
    elif sys.platform == "win32":
        assert winlogin._vault().CredReadW.argtypes[0] == ctypes.c_wchar_p
        with open(os.devnull) as nul, tempfile.TemporaryFile("w+") as file:
            assert nul.isatty() and not windows.is_console(nul) and not windows.is_console(file)
        assert not windows.is_console(nul) and not windows.is_console(io.StringIO())
        assert ctypes.sizeof(winlogin.Credential) == (80 if ctypes.sizeof(ctypes.c_void_p) == 8 else 52)


def test_windows_login_fields_signature_and_button():
    win, world, _ = make()
    user = Wnd(world, "Edit", parent=world.main)
    password = Wnd(world, "Edit", parent=world.main)
    button = Wnd(world, "Button", parent=world.main, text="로그인")
    styles = {user.h: 0x50000000, password.h: 0x50000020}
    win.u.GetWindowLongW = lambda h, i: styles.get(h, 0)
    win.u.IsWindowEnabled = lambda h: True
    with patch.object(winlogin, "_win", return_value=win):
        form = (4242, world.main.h, user.h, password.h)
        assert winlogin.find_form() == form
        with patch.object(windows, "signer", return_value=("Valid", "CN=Kakao Corp., O=Kakao Corp., C=KR")):
            assert winlogin.verified(4242) and not winlogin.verified(1)
            with patch.object(winlogin, "read", return_value=BLOB):
                assert login._fill(winlogin, form, False)["filled"]
        assert user.text == USER and password.text == PASSWORD and world.clip is None and not world.log
        with patch.object(windows, "signer", return_value=("Valid", "O=Kakao Corp.evil")):
            assert not winlogin.verified(4242)
        assert winlogin.login_button(form) == button.h
        Wnd(world, "Button", parent=world.main, text="Login")
        assert not winlogin.login_button(form)
        password.pid = 9
        assert not winlogin.find_form()
        password.pid, styles[password.h] = 4242, 0x50000000
        assert not winlogin.find_form()
        styles[password.h], world.panel.visible = 0x50000020, True
        assert not winlogin.find_form()
        world.locked = True
        assert code(winlogin.find_form) == "screen_locked"


def test_windows_login_window_of_26_10():
    """As observed: EVA_Window, an empty password box that is hidden, and a login button KakaoTalk draws itself."""
    win, world, _ = make()
    world.main.visible = False
    top = Wnd(world, "EVA_Window", title="카카오톡")
    user, password = Wnd(world, "Edit", parent=top), Wnd(world, "Edit", parent=top, visible=False)
    styles = {user.h: 0x50000080, password.h: 0x400000A0}
    win.u.GetWindowLongW = lambda h, i: styles.get(h, 0)
    win.u.IsWindowEnabled = lambda h: True
    posted = []
    win.u.PostMessageW = lambda *args: posted.append(args) or True
    with patch.object(winlogin, "_win", return_value=win), patch.object(winlogin, "read", return_value=BLOB), \
            patch.object(winlogin, "verified", return_value=True):
        form = (4242, top.h, user.h, password.h)
        assert winlogin.find_form() == form and winlogin.login_button(form) == password.h
        assert login._fill(winlogin, form, False)["filled"] and not posted
        assert login._fill(winlogin, form, True)["submitted"]
        assert (user.text, password.text) == (USER, PASSWORD)
        assert posted == [(password.h, 0x0100, 0x0D, 1), (password.h, 0x0101, 0x0D, 0xC0000001)], "Enter, once"
        win.u.PostMessageW = lambda *args: False
        assert code(lambda: login._fill(winlogin, form, True)) == "login_submit_unknown"
        Wnd(world, "Button", parent=top, text="다른 버튼")
        assert not winlogin.login_button(form), "an unknown layout is left to the user"
        user.visible = False
        assert not winlogin.find_form(), "both boxes hidden: another page, such as the QR code"
        user.visible = True
        assert winlogin.find_form() == form
        user.parent = password.parent = Wnd(world, "EVA_ChildWindow", parent=top)
        assert not winlogin.find_form(), "boxes deep inside another window"


class Element:
    pid = 123

    def __init__(self, role, *kids, **attrs):
        self.role, self.kids, self.attrs = role, list(kids), attrs
        self.identifier, self.title = attrs.get("AXIdentifier"), attrs.get("AXTitle")
        self.perform = Mock()

    def attr(self, name, default=None):
        if name == "AXValue" and self.attrs.get("AXSubrole") == "AXSecureTextField":
            raise AssertionError("read back the password")
        return self.attrs.get(name, default)

    def children(self):
        return self.kids

    def settable(self, name):
        return name == "AXValue"

    def set(self, name, value):
        self.attrs[name] = value

    def actions(self):
        return ["AXPress"]


def test_mac_targets_only_the_signed_out_main_window_and_secure_field():
    user = Element("AXTextField", AXEnabled=True)
    password = Element("AXTextField", AXSubrole="AXSecureTextField", AXEnabled=True)
    button = Element("AXButton", AXDescription="로그인", AXEnabled=True)
    main = Element("AXWindow", user, password, button, AXIdentifier=macos.MAIN_ID, AXTitle="로그인")
    app = Element("AXApplication", AXWindows=[main])
    with (patch.object(ax, "screen_locked", return_value=False), patch.object(ax, "trusted", return_value=True),
          patch.object(ax, "pid_of", return_value=123), patch.object(ax.Element, "app", return_value=app),
          patch.object(maclogin, "verified", return_value=True), patch.object(maclogin, "read", return_value=BLOB)):
        form = maclogin.find_form()
        assert form == (123, main, user, password)
        assert login._fill(maclogin, form, True)["submitted"]
        assert user.attrs["AXValue"] == USER and password.attrs["AXValue"] == PASSWORD
        button.perform.assert_called_once_with("AXPress")
        main.title = "카카오톡"
        assert not maclogin.find_form()
        main.title = "로그인"
        button.attrs["AXEnabled"] = False
        assert not maclogin.login_button(form)
        main.kids.append(Element("AXSheet"))
        assert not maclogin.find_form()
        main.kids.pop()
        password.attrs["AXSubrole"] = "AXSearchField"
        assert not maclogin.find_form()


run_all(globals(), "login")
