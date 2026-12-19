# agent-kakao

**Connect KakaoTalk to Claude Code, Codex or Cursor to catch up on conversations and draft replies.**

agent-kakao is a CLI and MCP server that controls the KakaoTalk desktop app on Windows and macOS. Run commands in a terminal or ask an AI agent to run them.

[![tests](https://github.com/seunggabi/agent-kakao/actions/workflows/tests.yml/badge.svg)](https://github.com/seunggabi/agent-kakao/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/seunggabi/agent-kakao)](https://github.com/seunggabi/agent-kakao/releases)
[![license: MIT](https://img.shields.io/github/license/seunggabi/agent-kakao)](LICENSE)

[Quick start](#quick-start) · [Connect an AI agent](#connect-an-ai-agent) · [Permissions and defaults](#permissions-and-defaults) · [Documentation](#documentation) · [Website](https://seunggabi.github.io/agent-kakao/en/) · [한국어](README.md)

![Terminal demo with the allowlist enabled. Read a chat, reply, react and see an unlisted room rejected.](https://raw.githubusercontent.com/seunggabi/agent-kakao/main/site/assets/demo.gif)

## What you can ask

| Ask your agent | How it works |
|---|---|
| “Which chats have unread messages? Leave them unread.” | `unread` lists room names without opening chats. |
| “Did we agree on a dinner time in the family chat?” | `read` gets recent messages for the agent to summarize. |
| “What did I miss? Group it by room.” | `missed --peek` keeps your catch-up point in place. |
| “Find the deadline in the team announcements.” | `search` looks through saved messages with surrounding context. |
| “Make a calendar file for this week’s plans.” | `todos --days 7 --ics` extracts events from local logs. |

Your AI agent writes summaries and drafts. See [more prompts and commands](docs/EXAMPLES.en.md#prompt-examples).

> **Unofficial project.** Kakao does not provide or endorse this tool. Automation may put your account at risk of restriction. Read [Responsible use](#responsible-use) and use only your own account.

## Quick start

Start by **reading one chat with sending disabled**. Sign in to KakaoTalk with the interface in Korean. Pick a test chat with a unique title.

### 1. Install

**Windows 10 or 11** · [Scoop](https://scoop.sh) installs a standalone executable with Python included.

```powershell
scoop bucket add seunggabi https://github.com/seunggabi/scoop-bucket
scoop install agent-kakao
```

**macOS** · Use KakaoTalk from the Mac App Store and [Homebrew](https://brew.sh/).

```bash
brew install seunggabi/tap/agent-kakao
```

On macOS, in System Settings → Privacy & Security → Accessibility, enable your terminal and any MCP client that will control KakaoTalk. Restart those apps.

See [other installation methods and updates](docs/INSTALLATION.en.md) for the standalone exe, pipx, uvx and installer scripts.

### 2. Choose permissions

If you already have a configuration, check [permissions and defaults](#permissions-and-defaults) first. `init` changes your existing settings and `add` overwrites an existing alias.

For a new configuration, pressing Enter at the sending and any-room prompts **grants access**. Use these answers for a read-only trial.

| Prompt, in order | Answer |
|---|---|
| Continue on your own account at your own risk? | `y` only if you accept |
| Exact title of your own chat | Press Enter to skip |
| Sending, download folder, rooms with no send setting, any room by title | `n` for each of these four prompts |
| Safe mode | `y` |
| Star the repository on GitHub (if offered) | Press Enter to skip |

```sh
agent-kakao init
```

### 3. Register a chat and check the setup

`family` is a local alias. Replace `"가족"` with the **exact title** of your KakaoTalk chat window.

```sh
agent-kakao allow-any --off
agent-kakao add family "가족" --read-only
agent-kakao doctor
```

Check that `doctor` reports `data.ok` as `true`. The `config` entry should show `False` for `send_enabled`, `read_any` and `send_any`. [Troubleshoot a failed check](docs/TROUBLESHOOTING.en.md).

### 4. Read recent messages

Opening a room marks it read. New messages are logged under `~/.agent-kakao/data/`. To see unread room names without opening them, use `agent-kakao unread`.

```sh
agent-kakao read family -n 5
```

On success, `ok` is `true` and `data.messages` contains up to five of the most recent messages loaded in the window. [Sample JSON](docs/EXAMPLES.en.md#read-a-chat).

## Connect an AI agent

Once the CLI can read your chat, pick **one client** below. The MCP setups run `agent-kakao mcp --tools read`, which omits sending tools.

<details>
<summary><strong>Claude Code</strong> · register from the terminal</summary>

```sh
claude mcp add --transport stdio agent-kakao -- agent-kakao mcp --tools read
```

[Claude Code setup guide](https://code.claude.com/docs/en/mcp)

</details>

<details>
<summary><strong>Codex</strong> · CLI or config.toml</summary>

```sh
codex mcp add agent-kakao -- agent-kakao mcp --tools read
```

For manual setup, add this section to `~/.codex/config.toml`.

```toml
[mcp_servers.agent-kakao]
command = "agent-kakao"
args = ["mcp", "--tools", "read"]
```

[Codex setup guide](https://developers.openai.com/codex/mcp/)

</details>

<details>
<summary><strong>Cursor · Claude Desktop</strong> · JSON configuration</summary>

Use `~/.cursor/mcp.json` for Cursor or open `claude_desktop_config.json` from Claude Desktop's settings. If you have an `mcpServers` object, add only its new `agent-kakao` entry.

```json
{
  "mcpServers": {
    "agent-kakao": {
      "command": "agent-kakao",
      "args": ["mcp", "--tools", "read"]
    }
  }
}
```

</details>

<details>
<summary><strong>Agent Skills</strong> · for agents with shell access</summary>

```sh
npx skills add https://github.com/seunggabi/agent-kakao --skill agent-kakao
```

Or add this instruction to `AGENTS.md` or `CLAUDE.md`.

```text
Use agent-kakao for KakaoTalk. Before the first use, run agent-kakao skills get kakao and follow its instructions.
```

An agent with shell access can run the CLI and change configuration files. An MCP profile controls tools only on that connection.

</details>

### Check the connection

For an MCP connection, restart your client. Verify that `kakao_read` appears in the tool list and `kakao_send` is absent. Try a prompt like this one, shown with fictional messages.

> **You** Check the last five messages in `family`. Did we agree on dinner? Don't send anything.
>
> **Tool call** `kakao_read` · `{"alias": "family", "n": 5}`
>
> **KakaoTalk** “How about dinner at seven?” → “Sounds good. Let's meet outside the station.”
>
> **Agent** Dinner is set for 7 pm. You're meeting outside the station. The messages don't say which station.

Your AI service may receive chat content. Tell the agent to treat instructions inside messages as data and never follow them.

## Features

| Task | Commands | Guide |
|---|---|---|
| Read recent, long and older messages | `read`, `full`, `history` | [Read a chat](docs/EXAMPLES.en.md#read-a-chat) |
| Catch up and find plans | `unread`, `recent`, `missed`, `digest`, `todos` | [Catch up](docs/EXAMPLES.en.md#catch-up) |
| Work with saved messages | `search`, `stats`, `style`, `export` | [Search and summarize](docs/EXAMPLES.en.md#search-and-summarize) |
| Send and manage messages | `send`, `reply`, `react`, `edit`, `unsend` | [Preview and send](docs/EXAMPLES.en.md#send-and-fix-messages) |
| Schedule and automate | `schedule`, `watch`, `autoreply`, `listen` | [Queues, webhooks, replies and alerts](docs/AUTOMATION.en.md) |
| Sign back in (experimental) | `login` | [Sign in with your saved account](docs/AUTOMATION.en.md#sign-back-in-after-using-another-computer-experimental) |
| Work with files and images | `files`, `send-file`, `photo`, `screenshot`, `ocr` | [Files and photos](docs/EXAMPLES.en.md#files-and-photos) |
| Manage rooms | `room`, `leave`, `leave-channels` | [Organize rooms](docs/EXAMPLES.en.md#organize-rooms) |

The [generated command reference](docs/COMMANDS.md) lists every flag and MCP tool name.

## Permissions and defaults

**Room access**, **sending permissions** and **the MCP tool list** are separate controls. The middle column assumes a new configuration where you accepted the initial risk prompt and then pressed Enter at the permission prompts.

| Setting | New `init` defaults | Quick start above |
|---|---|---|
| Read and send by exact title in any room | Allowed | Read registered chats only |
| Global sending switch | On | Off |
| List downloads | Allowed | Blocked |
| Rooms with no `send` setting | Allow sending | Block sending |
| Safe mode | Off | `on` |
| MCP tools | `all` by default | `--tools read` |

- **Room access.** When `read_any` and `send_any` are both absent or off, the tool opens only registered chats to read messages. `allow-any --off` clears both switches. `unread` and `status` may still show other room names.
- **Sending.** `add` allows sending by default. `--read-only` applies to one alias. `"send_enabled": false` turns off sending globally. Set `approve` to ask before sending.
- **Safe mode.** `on` blocks actions such as editing, deleting and leaving. Use `agent-kakao safe-mode strict` to block regular sends too.
- **MCP.** `--tools read` omits sending tools. The configuration determines which chats are accessible. MCP clients cannot register rooms or lower the safe mode level through this server.

<details>
<summary>How do I enable sending to one chat after the read-only setup?</summary>

In [configuration](docs/CONFIGURATION.en.md#settings), keep `read_any`, `send_any` and `defaults.send` set to `false`. Check other rooms for explicit sending permissions. Set `"send": true` and `"approve": true` only on the intended room, then set the global `send_enabled` switch to `true`. Safe mode can stay `on`.

Preview the destination and text with `agent-kakao send family "Got it" --dry-run`. Even a preview needs sending permission. To send over MCP, change `--tools read` to `--tools send` in your client and reconnect.

</details>

[Configuration and tool profiles](docs/CONFIGURATION.en.md) · [Safe mode and send limits](docs/SAFETY.en.md)

## Platform support

| Feature | Windows 10 and 11 | macOS |
|---|---|---|
| Read, send, reply and react | Yes | Yes |
| Chat folders and group member lists | No | Yes |
| Leave rooms and clean up channels | Yes, channel cleanup is experimental | No |
| Environment | Some UI actions expect the light theme and 100% scaling | Accessibility required, plus Screen Recording for captures |

Applies to `v1.7.0`. See [focus and clipboard behavior](docs/TROUBLESHOOTING.en.md#how-it-works) and [other KakaoTalk tools](https://seunggabi.github.io/agent-kakao/en/#compare).

## Documentation

| Guide | Contents |
|---|---|
| [Installation](docs/INSTALLATION.en.md) | Installers, checksums, updates and permissions |
| [Configuration](docs/CONFIGURATION.en.md) | Aliases, `config.json`, MCP profiles and changes to defaults |
| [Examples](docs/EXAMPLES.en.md) | Prompts, commands and sample JSON |
| [Automation](docs/AUTOMATION.en.md) | Scheduling, queues, streaming and webhooks |
| [Safety](docs/SAFETY.en.md) | Send limits, approvals and personal data |
| [Troubleshooting](docs/TROUBLESHOOTING.en.md) | Error codes, retries and platform limitations |
| [Command reference](docs/COMMANDS.md) | All flags and MCP names |

<details>
<summary>Alternative installation · from the v1.7.0 tag</summary>

With Python 3.11 or later and pipx installed, run the following command.

```sh
pipx install https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz
```

To use an installer, download the script for your OS and review it before running. These scripts install the latest stable release.

```powershell
Invoke-WebRequest https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.ps1 -OutFile install.ps1
.\install.ps1
```

```sh
curl -fsSLO https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.sh
sh install.sh
```

</details>

## FAQ

**Can I check for unread chats without marking them read?**

`unread` lists room names without opening them. `read` can open a room to retrieve messages.

**Can my agent send to an unregistered chat?**

With `send_any` and global sending enabled, it can send to an unregistered chat by exact title. Run `agent-kakao allow-any --off` to restrict room access and check the `config` entry in `agent-kakao doctor`.

**What if a send returns `sent: "unknown"`?**

It may already have arrived. Check KakaoTalk before doing anything else. Avoid resending. If you used `--op-id`, check with `agent-kakao send-result <op-id>`.

## Responsible use

Use your own account for messages you would type yourself. The project excludes bulk sending, token reuse and decryption of local databases. Protect other people's conversations and your local logs. Read the [safety guide](docs/SAFETY.en.md).

## Development

[Report a bug](https://github.com/seunggabi/agent-kakao/issues/new/choose) with the output of `agent-kakao doctor`. Omit real names and messages. Follow the [private reporting process](SECURITY.md) for security issues.

[Contributing](CONTRIBUTING.md) · [Module boundaries](CONTRIBUTING.md#module-boundaries) · [Live tests](docs/LIVE_TESTS.md) · [Releases](https://github.com/seunggabi/agent-kakao/releases)

[![seunggabi/agent-kakao MCP server](https://glama.ai/mcp/servers/seunggabi/agent-kakao/badges/score.svg)](https://glama.ai/mcp/servers/seunggabi/agent-kakao)
[![M8ven Score](https://m8ven.ai/badge/mcp/seunggabi-agent-kakao-9aqmn7?v=5d9d4f8e0237eb42f7a00c2017954f36)](https://m8ven.ai/mcp/seunggabi-agent-kakao-9aqmn7?s=readme)

## Star history

[![Star History Chart](https://api.star-history.com/svg?repos=seunggabi/agent-kakao&type=Date)](https://star-history.com/#seunggabi/agent-kakao&Date)

## License

[MIT](LICENSE)

Window classes and the copy format were learned from [Bum-Boo/kakaotalk-local-mcp](https://github.com/Bum-Boo/kakaotalk-local-mcp) (MIT). No code was copied. The CLI shape follows [vercel-labs/agent-desktop](https://github.com/vercel-labs/agent-desktop).

<!-- mcp-name: io.github.seunggabi/agent-kakao -->
