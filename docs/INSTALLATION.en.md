# Installation and updates

[한국어](INSTALLATION.md) · [Quick start](../README.en.md#quick-start) · [Commands](COMMANDS.md)

You need:

- KakaoTalk for Windows on Windows 10 or 11, or KakaoTalk for Mac from the Mac App Store (tested with 26.10.0)
- KakaoTalk signed in, with the interface set to Korean
- Python 3.11 or later. The Windows standalone `agent-kakao.exe` does not need it.

Choose one method. [Windows](#windows) · [macOS](#macos) · [Python](#python) · [Initial setup](#initial-setup) · [Updates](#updates)

## Windows

Install with [Scoop](https://scoop.sh). You do not need Python.

```powershell
scoop bucket add seunggabi https://github.com/seunggabi/scoop-bucket
scoop install agent-kakao
```

### Standalone executable and checksum

Every [release](https://github.com/seunggabi/agent-kakao/releases) has a 64-bit `agent-kakao.exe` and its SHA-256 in `agent-kakao.exe.sha256`.

1. Download both files and compare the checksums. If the values differ, do not run the file. Delete it.

   ```powershell
   $base = "https://github.com/seunggabi/agent-kakao/releases/latest/download"
   Invoke-WebRequest "$base/agent-kakao.exe" -OutFile agent-kakao.exe
   Invoke-WebRequest "$base/agent-kakao.exe.sha256" -OutFile agent-kakao.exe.sha256
   (Get-FileHash agent-kakao.exe -Algorithm SHA256).Hash.ToLower()   # must equal the first value below
   Get-Content agent-kakao.exe.sha256
   ```

2. Move the exe to a folder on `PATH`.
3. The exe is not code-signed, so SmartScreen may warn on the first run. Click More info, then Run anyway.

### PowerShell installer

```powershell
Invoke-WebRequest https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.ps1 -OutFile install.ps1
.\install.ps1
```

Read the file before you run it. The script installs the latest stable release and runs `doctor` at the end.

- **With Python 3.11 or later,** it installs with pipx, or with pip if pipx is missing. A pip install also adds the Python `Scripts` folder to your user `PATH`.
- **Without Python,** it asks whether to download `agent-kakao.exe`. Only `y` downloads it. It installs the exe to `%LOCALAPPDATA%\Programs\agent-kakao` only if the SHA-256 matches the release.
- To take the exe even with Python installed, or without the prompt, run `$env:AGENT_KAKAO_EXE = "1"` first.
- Running it again over an exe install updates the exe. To switch to a pip install, install Python 3.11 or later, delete `%LOCALAPPDATA%\Programs\agent-kakao` and run it again.

If `agent-kakao` is not found, the Python `Scripts` folder is not on `PATH`. After the script, open a new terminal. After a manual install, add the folder this command prints to `PATH`.

```powershell
python -c "import sysconfig; print(sysconfig.get_path('scripts'))"
```

## macOS

Install with Homebrew. It also brings a suitable Python.

```bash
brew install seunggabi/tap/agent-kakao
```

You can also use the installer script. Download it and review it before you run it. It installs with Homebrew when present, otherwise with pipx, otherwise with `pip install --user`, and then runs `doctor`.

```bash
curl -fsSLO https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.sh
sh install.sh
```

After `pip install --user`, `~/Library/Python/3.x/bin` may not be on `PATH`. pipx avoids this.

### Accessibility permission

The app that runs the command needs the Accessibility permission. That is Terminal, iTerm, or an MCP client such as Claude Code or Claude Desktop.

1. Open System Settings → Privacy & Security → Accessibility and switch that app on.
2. Restart the app.
3. Check the permission. The accessibility check fails until the permission is given.

   ```bash
   agent-kakao doctor
   ```

## Python

Every release is also on [PyPI](https://pypi.org/project/agent-kakao/).

```sh
pipx install agent-kakao
```

You can also install a GitHub release tag directly. These install a tag, never main.

```sh
pip install "agent-kakao @ https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz"
pipx install https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz
```

### Run with uvx, without installing

Prefix each [quick start](../README.en.md#quick-start) command with `uvx`. Start with `uvx agent-kakao init`, and register your chat before you connect an MCP client. The client starts the stdio server with this command.

```sh
uvx agent-kakao mcp --tools read
uvx --from https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz agent-kakao mcp --tools read
```

The second line fetches the release tag instead of the PyPI package.

## Initial setup

```sh
agent-kakao init
agent-kakao doctor
```

For a read-only setup, answer as in the [quick start table](../README.en.md#2-choose-permissions).

`init` asks, in order: the risk prompt, your own chat's title, sending, the download-folder listing, sending from rooms with no `send` setting (`defaults.send`), reading and sending to any room by exact title (`allow-any --send`), and safe mode. From sending through the any-room prompt, Enter means yes. At the safe-mode prompt, Enter means no. A value already in the configuration is the default instead. Answering `n` at the any-room prompt turns off `send_any` only and keeps an existing `read_any`. To turn both off, run `agent-kakao allow-any --off`.

At the end, `init` asks once whether to star this repository through `gh`. It asks only in a terminal, with `gh` installed, and if you have not starred it yet. Only `y` stars it. If `gh` is missing or not signed in, it prints the repository link instead. Set `AGENT_KAKAO_NO_STAR=1` to turn the prompt off.

`doctor` checks the OS and Python versions, the configuration switches, whether KakaoTalk is running and is a tested version, its executable signature, the clipboard history and unconfirmed sends. The output leaves out room titles and paths, so you can paste it into an issue. Check `data.ok` and each check.

## Updates

| Installed with | Update |
|---|---|
| Scoop | `scoop update agent-kakao` |
| Homebrew | `brew upgrade agent-kakao` |
| pipx | `pipx upgrade agent-kakao` |
| pip | `agent-kakao self-update` (installs the latest stable release) |
| Standalone exe | Download the new exe from Releases or run the PowerShell installer again. In the exe, `self-update` returns `managed_by_binary` |
