# Installation and updates

[한국어](INSTALLATION.md) · [Quick start](../README.en.md#quick-start) · [Commands](COMMANDS.md)

Windows 10 or 11 with KakaoTalk for Windows, or macOS with KakaoTalk for Mac from the Mac App Store (tested with 26.10.0). KakaoTalk must be logged in. Python 3.11 or later. Standard library only. On Windows, the single-file `agent-kakao.exe` needs no Python at all.

Set the KakaoTalk interface to Korean. Choose one method. [Windows](#windows) · [macOS](#macos) · [Python](#python) · [Initial setup](#initial-setup)

## Windows

Since 1.2.0, every release has a standalone 64-bit `agent-kakao.exe` with its own Python, and its SHA-256 in `agent-kakao.exe.sha256`, on [Releases](https://github.com/seunggabi/agent-kakao/releases). Releases up to 1.1.0 do not have it.

With [Scoop](https://scoop.sh) (update with `scoop update agent-kakao`):

```powershell
scoop bucket add seunggabi https://github.com/seunggabi/scoop-bucket
scoop install agent-kakao
```

### Standalone executable and checksum

Or download the exe and check its checksum before running it. If the two values differ, delete the file:

```powershell
$base = "https://github.com/seunggabi/agent-kakao/releases/latest/download"
Invoke-WebRequest "$base/agent-kakao.exe" -OutFile agent-kakao.exe
Invoke-WebRequest "$base/agent-kakao.exe.sha256" -OutFile agent-kakao.exe.sha256
(Get-FileHash agent-kakao.exe -Algorithm SHA256).Hash.ToLower()   # must equal the first value below
Get-Content agent-kakao.exe.sha256
```

Move it to a folder on `PATH`. It is not code-signed, so SmartScreen may warn on first run ("More info", "Run anyway"). In the exe, `self-update` returns `managed_by_binary`; update with Scoop, by running the one-line installer again, or by downloading the new exe.

### PowerShell installer

The one-line PowerShell installer also works. With Python 3.11 or later it installs with pipx or pip, fixes `PATH` and runs `doctor`. Without Python it offers to download `agent-kakao.exe` instead and installs it to `%LOCALAPPDATA%\Programs\agent-kakao` only if its SHA-256 matches the one on the release. Set `$env:AGENT_KAKAO_EXE = "1"` first to take the exe even when Python is there, or without being asked; where it cannot ask, it downloads nothing, and an empty answer counts as no. Running it again over an exe install updates the exe. To go back from the exe to a pip install, install Python 3.11 or later, delete `%LOCALAPPDATA%\Programs\agent-kakao` and run it again.

```powershell
irm https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.ps1 | iex
```

If `agent-kakao` is not found after a pip install, the Python Scripts folder is not on `PATH`. The one-line installer fixes this.

```powershell
python -c "import sysconfig; print(sysconfig.get_path('scripts'))"
```

## macOS

With Homebrew, which also brings a suitable Python:

```bash
brew install seunggabi/tap/agent-kakao
brew upgrade agent-kakao   # upgrade later (instead of self-update)
```

Or download [install.sh](../install.sh), read it, then run it. It installs with Homebrew when present, otherwise with pipx, otherwise with `pip install --user`, and runs `doctor`. Or install by hand with the `pip` or `pipx` commands in [Python](#python).

```bash
curl -fsSLO https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.sh
sh install.sh
```

The app that runs the command needs the Accessibility permission: Terminal, iTerm, or the MCP client (Claude Code, Claude Desktop). Open System Settings, Privacy & Security, Accessibility, switch that app on, and start it again. Then check:

```bash
agent-kakao doctor        # its accessibility check fails until the permission is given
```

On macOS, `~/Library/Python/3.x/bin` may not be on `PATH` after `pip install --user`; pipx avoids this.

## Python

Every release is also on [PyPI](https://pypi.org/project/agent-kakao/):

```sh
pipx install agent-kakao
```

With uvx you can run the CLI without installing it. Prefix each [quick start](../README.en.md#quick-start) command with `uvx`, starting with `uvx agent-kakao init`. Register your chat before connecting an MCP client. The client starts the stdio server using the following command.

```sh
uvx agent-kakao mcp --tools read
```

Or install a GitHub release with pip or pipx by hand. These install a release tag, never main:

```bash
pip install "agent-kakao @ https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz"
pipx install https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz   # or with pipx
uvx --from https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz agent-kakao mcp --tools read   # run the MCP server without installing
```

## Initial setup

For a read-only setup, follow the [recommended answers](../README.en.md#quick-start). Pressing Enter at the any-room prompt on a new configuration enables reading and sending to any room by exact title. Answering no on an existing setup preserves `read_any`. Use `agent-kakao allow-any --off` to disable both switches.

```bash
agent-kakao init          # interactive first-run setup: risk, own chat, sending, files, room send default, allow-any --send, safe mode
agent-kakao doctor        # health checks you can paste in an issue (no room titles or paths)
```

At the end, when it runs in a terminal and `gh` is installed, `init` offers once to star this repository through `gh` if you have not yet. The default is no, and only an explicit `y` stars it. If you already starred it, it says nothing; if `gh` is missing or not signed in, it prints the repository link once and does not ask. Set `AGENT_KAKAO_NO_STAR=1` to turn it off.

Check `data.ok` and each individual check in `doctor`.

## Updates

Use `scoop update agent-kakao`, `brew upgrade agent-kakao` or `pipx upgrade agent-kakao` with the package manager you installed with. Replace a standalone exe from Releases. For a pip installation, run `agent-kakao self-update` to install the latest stable release.
