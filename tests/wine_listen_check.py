"""Optional Linux integration check with Wine, Xvfb and an unpacked Windows Python.

Run python3 tests/wine_listen_check.py from the checkout (docs/WINE.md).
The only app in the temporary Wine desktop is a fixture with a minimized
main window. No KakaoTalk installation, account or network is required.
"""
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time


def fixture():
    import ctypes as c
    from ctypes import wintypes as w

    u = c.WinDLL("user32", use_last_error=True)
    class WindowClass(c.Structure):
        _fields_ = [("style", w.UINT), ("proc", c.c_void_p), ("extra", c.c_int), ("bytes", c.c_int),
                    ("instance", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE),
                    ("brush", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]

    cls = WindowClass(proc=c.cast(u.DefWindowProcW, c.c_void_p), name="SignalFixture")
    if not u.RegisterClassW(c.byref(cls)):
        raise c.WinError(c.get_last_error())
    u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_int, c.c_int,
                                  c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    u.CreateWindowExW.restype = w.HWND

    def create(ex, title, style, x, y, width, height, parent=None):
        hwnd = u.CreateWindowExW(ex, "Static" if parent else cls.name,
                                 title, style, x, y, width, height, parent, None, None, None)
        if not hwnd:
            raise c.WinError(c.get_last_error())
        return hwnd

    def pump(seconds):
        msg = w.MSG()
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            while u.PeekMessageW(c.byref(msg), None, 0, 0, 1):
                u.TranslateMessage(c.byref(msg))
                u.DispatchMessageW(c.byref(msg))
            time.sleep(.01)

    main = create(0, "Synthetic main", 0x00CF0000, 20, 20, 390, 640)
    u.ShowWindow(main, 1)
    pump(.3)
    u.ShowWindow(main, 6)
    assert u.IsIconic(main)
    Path("ready").touch()
    for _ in range(150):
        if Path("start").exists():
            break
        pump(.1)
    else:
        raise AssertionError("listener startup timeout")
    for title, preview in [("테스트", "하나"), ("Other room", "private"), ("테스트", "둘 📅")]:
        # Non-activating WS_POPUP with two standard read-only text children.
        popup = create(0x08000088, "Synthetic alert", 0x80000000, 700, 540, 288, 96)
        create(0, title, 0x50000000, 6, 5, 255, 25, popup)
        create(0, preview, 0x50000000, 6, 35, 255, 30, popup)
        u.ShowWindow(popup, 4)
        pump(.55)
        u.DestroyWindow(popup)
        pump(.25)
    assert u.IsIconic(main), "a listener restored the main window"
    u.DestroyWindow(main)


def check(root, work):
    # Copy the *test interpreter* to give the fixture the same WM_CLASS and
    # process name that the two listeners look for. Never run the installed app.
    runtime = work / "python"
    source = Path(os.environ.get("AGENT_KAKAO_WINE_PYTHON", root / "build/wine-python/python.exe"))
    if not source.is_file() or not any(source.parent.glob("python*._pth")):
        raise SystemExit("Unpack Windows embeddable Python first (docs/WINE.md)")
    shutil.copytree(source.resolve().parent, runtime)
    fake = runtime / "KakaoTalk.exe"
    shutil.copyfile(runtime / "python.exe", fake)
    shutil.copyfile(__file__, work / "fixture.py")
    os.environ.update(WINEPREFIX=str(work / "prefix"), HOME=str(work), WINEDEBUG="-all",
                      WINEDLLOVERRIDES="mscoree,mshtml=", XDG_CONFIG_HOME=str(work / "config"),
                      XDG_DATA_HOME=str(work / "data"), AGENT_KAKAO_WINE_PYTHON=str(runtime / "python.exe"))
    os.environ.pop("AGENT_KAKAO_HOME", None)
    os.environ.pop("AGENT_KAKAO_WEBHOOK_SECRET", None)
    win = [str(root / "tools/wine-agent-kakao")]
    subprocess.run([*win, "add", "sample", "테스트", "--read-only"], check=True, timeout=60,
                   stdout=subprocess.DEVNULL)
    app = subprocess.Popen(["wine", str(fake), "fixture.py"], cwd=work)
    readers = []
    try:
        for _ in range(150):
            if (work / "ready").exists():
                break
            assert app.poll() is None, "fixture stopped before creating a window"
            time.sleep(.1)
        assert (work / "ready").exists(), "fixture did not start"
        for cmd in ([sys.executable, "-m", "agent_kakao.cli", "listen"], [*win, "listen"],
                    [*win, "listen", "--preview", "--rooms", "sample"]):
            readers.append(subprocess.Popen([*cmd, "--duration", "7"], cwd=root, text=True,
                                            encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        # Start only after every subscriber has actually attached. Wine may
        # also emit non-JSON setup diagnostics during the first run.
        for reader in readers:
            end = time.monotonic() + 10
            while select.select([reader.stderr], [], [], max(0, end - time.monotonic()))[0]:
                line = reader.stderr.readline()
                if not line:
                    raise AssertionError(f"listener exited during startup: {reader.args}")
                if line.startswith("{"):
                    item = json.loads(line)
                    assert item["type"] != "error", item
                    if item.get("running") is True:
                        break
            else:
                raise AssertionError(f"listener did not attach: {reader.args}")
        (work / "start").touch()
        assert app.wait(timeout=10) == 0
        for index, reader in enumerate(readers):
            out, err = reader.communicate(timeout=15)
            assert reader.returncode == 0, (out, err)
            rows = [json.loads(line) for line in out.splitlines()]
            assert "private" not in out + err and "Other room" not in out + err
            assert "테스트" not in out + err and all(row["untrusted"] for row in rows)
            if index < 2:
                assert [r["type"] for r in rows] == ["popup"] * 3, (out, err)
                assert "하나" not in out + err and "둘" not in out + err
            else:
                assert [(r["type"], r["room"], r["text"]) for r in rows] == [
                    ("preview", "sample", "하나"), ("preview", "sample", "둘 📅")], (out, err)
        print("Wine popup checks passed: X11 3, Win32 3, allowlisted previews 2, main stayed minimized")
    finally:
        for proc in [*readers, app]:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    if sys.platform == "win32":
        if Path(__file__).name == "fixture.py" and Path(sys.executable).name == "KakaoTalk.exe":
            fixture()
        else:
            raise SystemExit("Start this check on Linux")
    elif sys.argv[1:] == ["--isolated"]:
        with tempfile.TemporaryDirectory() as folder:
            try:
                check(Path(__file__).resolve().parents[1], Path(folder))
            finally:
                if os.environ.get("WINEPREFIX") == str(Path(folder) / "prefix"):
                    subprocess.run(["wineserver", "-k"], timeout=10, check=False)
    else:
        subprocess.run(["xvfb-run", "-a", "dbus-run-session", "--", sys.executable, __file__, "--isolated"],
                       check=True)
