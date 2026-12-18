# Room and agent configuration

[한국어](CONFIGURATION.md) · [Quick start](../README.en.md#quick-start) · [Commands](COMMANDS.md)

[Aliases](#aliases) · [Any room](#any-room) · [Settings](#settings) · [MCP](#mcp) · [CLI only](#cli-only)

> **Check permissions first.** On a new setup, accepting the defaults for sending and any-room access in `init` allows sending to unregistered chats by exact title. Check `send_enabled`, `read_any` and `send_any` with `agent-kakao doctor`. [Start with reading only](../README.en.md#quick-start).

## Aliases

Add the rooms the agent may use. The title must match the chat window title exactly.

```bash
agent-kakao add me "My Name"              # your own chat: a safe place to try sending
agent-kakao add family "Family" --read-only  # read only; without it a room may send (--send is still accepted, a no-op)
agent-kakao rooms
agent-kakao remove family                  # take a room off the list
# re-running add on an existing alias rewrites it: send becomes true unless --read-only, and per-room keys like approve are dropped
```

## Any room

To skip the allowlist, let the agent use any chat by its exact title. Reading opens up first. Sending to any room is a separate switch:

```bash
agent-kakao allow-any          # read any room by exact title, send only to rooms with send
agent-kakao allow-any --send   # also send to any room (send_enabled: false and the limits still apply)
agent-kakao allow-any --off    # back to the allowlist
```

Safe mode narrows what an agent may do, for any room:

```bash
agent-kakao safe-mode on       # refuse edit, unsend, leave, leave-channels, autoreply, send-file, schedule, selftest
agent-kakao safe-mode strict   # also refuse every send: send, reply, react, ask, flush, run (a dry run still works)
agent-kakao safe-mode status   # off, on or strict, and what it refuses
agent-kakao safe-mode off      # back to normal; terminal only, MCP refuses it
```

`read_any` makes every chat's text reachable by the agent, including group chats where anyone can write instructions. `send_any` lets a misread title or a prompt injection reach any chat. Prefer the allowlist for rooms you send to.

## Settings

Config lives in `~/.agent-kakao/config.json` (override with `AGENT_KAKAO_HOME`). Sending needs both `send_enabled` and the room's `send`; `send_enabled` and `files` count as on when the key is absent, and so does a room's `send` when neither the room nor `defaults` sets it.

This example **enables sending** and asks for confirmation in the family chat. Messages to that room have a 300-character limit.

```json
{
  "send_enabled": true,
  "files": true,
  "keywords": ["회의", "마감"],
  "defaults": {"max_per_minute": 10, "min_interval_s": 3},
  "rooms": {
    "me": {"title": "My Name", "send": true},
    "family": {"title": "Family", "send": true, "approve": true, "max_chars": 300}
  }
}
```

Defaults in this table apply when a key is **absent**. The interactive `init` command can write different values.

| Setting | Default | What it controls |
|---|---|---|
| `send_enabled` | `true` | top-level switch for all sends, edits, deletes, room changes and leaving; `false` refuses them whatever the room says |
| `read_any` | `false` | read any chat by exact title. Enabling `send_any` also allows reading |
| `send_any` | `false` | send to any chat by its exact title (refused while `send_enabled` is `false`) |
| `files` | `true` | allow `files` and `ocr` on the download folder; it holds files from every room, so set `false` to keep agents out |
| `download_dir` | Windows `Documents\카카오톡 받은 파일`, macOS `~/Downloads` | where KakaoTalk saves files. On macOS that folder also holds what other apps downloaded, so without `download_dir` only its top level is listed; the Windows folder and a folder you set keep their subfolders |
| `download_top_only` | `false` | `true` reads a broad `download_dir` (home, `~/Downloads`, `~/Documents` or a folder above home, such as a drive root) at its top level only (`files`, `ocr`) |
| `safe_mode` | `false` | refuse `edit`, `unsend`, `send-file`, `schedule`, `autoreply`, `leave`, `leave-channels`, `selftest`, and hold scheduled messages; `init` asks too. `"strict"` also refuses `send`, `reply`, `react`, `ask`, `flush` and `run` |
| `mcp_tools` | `all` | MCP tool profile: `read`, `send` or `all` (`agent-kakao mcp --tools` overrides it) |
| `leave_channels_max` | none | `leave-channels` leaves at most this many rooms per run; more is refused with `leave_cap` |
| `experimental` | `false` | allow chip-driven commands (`channels`, `leave --channel`, `leave-channels`) that can misfire |
| `history_export` | `false` | on Windows, `history` reads the whole chat with KakaoTalk's own "save chat" (Ctrl+S in the chat window) instead of scrolling: seconds instead of minutes, and long messages are not cut, but it takes focus for a few seconds and the save dialog's default folder becomes `saved-chats`. Falls back to scrolling when it fails |
| `keywords` | none | words `digest` counts and `watch` looks for |
| `mention_names` | none | names `autoreply --mention` answers to, besides your own name in the room |
| `send` | `true` | per room: sends to this room; `false` makes it read only. `add` writes `true`, `add --read-only` writes `false`; `"send": false` in `defaults` makes every room without the key read only |
| `approve` | `false` | per room: a Yes/No dialog on this PC before each send (2-minute timeout) |
| `signature` | none | per room: a line added under messages the tool sends |
| `max_per_minute` | 10 | sends per minute across rooms (`null` turns it off) |
| `min_interval_s` | 3 | gap between sends to one room (`null` turns it off) |
| `max_sends` | none | total sends to a room |
| `max_chars` | 1000 | message length, signature included (`null` turns it off) |
| `duplicate_window_s` | 60 | refuse the same text to the same room within this many seconds (`null` turns it off) |
| `max_unconfirmed` | 2 | unconfirmed sends in a row before sending stops (`null` turns it off) |
| `autoreply_max_per_hour` | none | per room: `autoreply` sends at most this many replies an hour; more are skipped (`autoreply_cap`) |
| `reply_wait_s` | none | block follow-ups until the other side answers or this many seconds pass |
| `queue_when_locked` | `true` | queue sends while the computer is locked; `run` or `flush` sends them later |
| `keep_messages` | all | messages kept in the local log |
| `poll_s` | 2 | how often `ask`/`wait` read the room |
| `auto_open` | `true` | open a closed allowlisted room by searching the chat list |
| `lock_wait_s` | 60 | `defaults` only: how long a command waits in line while another one uses KakaoTalk, then `busy` |

Room values override `defaults`, which override the table.

### Changed defaults

Since 1.2.0 the defaults are more permissive. A value you wrote in the config is kept; only absent keys behave differently.

- A config without `send_enabled` now counts as on. Rooms with `"send": true` can send, edit, delete and use `room`, and `leave` and the experimental `leave-channels`, which check only the global switch, work too. Write `"send_enabled": false` to keep the old behaviour.
- Without `files`, the download-folder listing (`files`) and `ocr` on that folder are on. Write `"files": false` to keep them off.
- `add` now makes a room that may send; `add --read-only` makes a read-only one. Rooms added earlier without `--send` are stored with `"send": false` and stay read only. `--send` is still accepted and does nothing.
- A room with no `send` key (written by hand) can now send. Write `"send": false` in that room to keep it read only, or in `defaults` for every such room; `init` asks this and writes `defaults.send`.
- Running `init` (a new setup, or again on a config that has no `send_any` yet, such as one from 1.1.0) allows reading and sending to any chat by its exact title (`read_any`, `send_any`) unless you answer `n`; `agent-kakao allow-any --off` reverts it. A config without these keys that `init` never touched still means allowlisted rooms only.
- `init` takes Enter as yes for the sending, files, "rooms without their own send setting may send" and allow-any `--send` questions, and as no for the safe-mode question. A value already in the config is the default instead. Answering no to allow-any `--send` turns off `send_any` only; an existing `read_any` stays.

MCP clients cannot add rooms or enable sending after you turn it off.

## MCP

For read access, start with [client setup](../README.en.md#connect-an-ai-agent). The `mcp` examples without a profile below expose **every MCP tool** unless you set `mcp_tools`. Room and sending policies still apply.

`agent-kakao mcp` serves the commands as tools over stdio (`kakao_read`, `kakao_send`, `kakao_unread`, ...). Each returns the same envelope as the CLI. The tool list is in [docs/COMMANDS.md](COMMANDS.md).

Claude Code (`~/.claude.json`), Cursor (`~/.cursor/mcp.json`) and Claude Desktop (`claude_desktop_config.json`):

```json
{ "mcpServers": { "agent-kakao": { "command": "agent-kakao", "args": ["mcp"] } } }
```

Without an install, uvx fetches it from PyPI:

```json
{ "mcpServers": { "agent-kakao": { "command": "uvx", "args": ["agent-kakao", "mcp"] } } }
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.agent-kakao]
command = "agent-kakao"
args = ["mcp"]
```

Tool profiles (optional). By default the server lists every tool, as before (37 tools, a `tools/list` reply of about 22.4 KB). To give an agent a smaller list and less context, pin a profile in the client config:

```json
{ "mcpServers": { "agent-kakao": { "command": "agent-kakao", "args": ["mcp", "--tools", "read"] } } }
```

| Profile | Tools | `tools/list` |
|---|---|---|
| `read` | `skills`, `status`, `doctor`, `rooms`, `folders`, `members`, `read`, `history`, `full`, `recent`, `missed`, `unread`, `search`, `digest`, `todos`, `stats`, `safe_mode` (17) | about 9.6 KB |
| `send` | `read` plus `send`, `send_result`, `ask`, `wait`, `queue`, `cancel` (23) | about 12.2 KB |
| `all` (default) | every MCP tool (37, including `reply` and `react`) | about 22.4 KB |

`"mcp_tools": "read"` in config.json does the same for every client; `--tools` wins over it. Calling a tool outside the profile returns error `tool_not_in_profile` (`retry: no`).

A raw call, to see the protocol:

```powershell
'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"kakao_read","arguments":{"alias":"me","n":5}}}' | agent-kakao mcp
```

## CLI only

An agent on MCP cannot widen its own access, run programs, or do things a person should watch.

| Command | Why it is CLI only |
|---|---|
| `init`, `add`, `remove`, `allow-any` | they change the allowlist |
| `safe-mode off` | an agent cannot widen its own scope; `kakao_safe_mode` refuses `off` |
| `reset` | it allows sending again after unconfirmed sends; a person checks KakaoTalk first |
| `watch --hook`, `--webhook`, `--ndjson`, `autoreply` | they run a command for each message or ship it elsewhere (`kakao_watch` has no hook or webhook) |
| `self-update` | it runs pip |
| `mcp` | it is the server itself |
| `flush`, `run` | they send queued messages unattended; you start them yourself or from Task Scheduler |
| `leave`, `channels`, `leave-channels` | they leave rooms or click the chat list's filter chips; a person watches the screen |
| `selftest` | it sends, edits and deletes a real message; a person watches it |
| `open-windows` | a quick shell check; `kakao_status` reports the same windows |

If an agent has shell or file access, it can run `add` or change your configuration independently of this MCP server.
