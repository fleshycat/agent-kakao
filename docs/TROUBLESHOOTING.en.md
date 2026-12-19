# Troubleshooting and platform behavior

[한국어](TROUBLESHOOTING.md) · [Quick start](../README.en.md#quick-start) · [Commands](COMMANDS.md)

[Error codes](#error-codes) · [Limits](#limits) · [How it works](#how-it-works)

## First run

1. Check `data.ok` and `data.checks` in `agent-kakao doctor`. The outer `ok` only says the check ran. If `config` fails, finish [initial setup](INSTALLATION.en.md#initial-setup).
2. Make sure KakaoTalk is signed in and uses the Korean UI. On macOS, the app that runs the command needs the Accessibility permission.
3. Check your aliases with `agent-kakao rooms`.
4. `agent-kakao status` shows the KakaoTalk version, open windows, unconfirmed sends and selftest state. It includes room titles and paths, so remove them before sharing.

For an issue, paste the output of `agent-kakao doctor`. It leaves out room titles and paths.

## Error codes

`error.retry` says whether the same call may be repeated.

- `safe`: nothing was sent; run it again. `focus_failed`, `paste_mismatch`, `clipboard_busy`, `control_not_found`, `empty_transcript`, `search_unavailable`, `chat_tab_unavailable`, `member_list_not_observed`, `folder_reload_not_observed`, `snapshot_changed`.
- `wait`: run it again later. `rate_limited`, `awaiting_reply`, `busy`, `screen_locked`, `kakao_not_responding`.
- `no` (every other code): do not repeat; fix the cause or ask a person.

| Code | Meaning | Do |
|---|---|---|
| `room_not_allowed` | the room is not on the allowlist | check the alias. Register a new one with `agent-kakao add <alias> "<exact title>" --read-only` |
| `send_disabled` | sending is off (`"send_enabled": false`, or the room's `"send": false`). Edit, delete, room actions and leaving need it too | a person changes the config |
| `room_not_found` | no room has that title | check the exact title and the sign-in. After you sign in on another PC and come back, the chat list is empty until a message arrives; send one to the room from your phone |
| `room_ambiguous` | several windows have the same title | rename the rooms in KakaoTalk |
| `input_not_empty` | the room's input holds a draft, or a reply bar is open | send or clear the draft, close the bar, run again |
| `rate_limited` | a per-minute limit or the minimum gap was hit | wait |
| `duplicate_send` | the same text went to that room within `duplicate_window_s` (60 s) | check the chat; resend only after the window if you really mean it |
| `circuit_open` | sends in a row could not be confirmed, so sending stopped | check KakaoTalk, then a person runs `agent-kakao reset` |
| `awaiting_reply` | the room sets `reply_wait_s` and no answer came yet | wait for the answer or the time |
| `busy` | another agent-kakao command (named in the message) held KakaoTalk longer than `lock_wait_s` | wait |
| `bubble_is_reply` | your last message is a reply; edit and delete refuse it because the quoted message could be hit | do it in KakaoTalk |
| `bubble_not_last` | the bubble to edit or delete is not at the bottom (scrolled up, or something new arrived) | scroll the chat to the bottom, run again. For `full`, just run again |
| `bubble_mismatch` | the chat changed since it was read (`reply` / `react`: the count of identical messages differs), or a bubble was not what was expected. Also on Windows `reply` / `react` when the target text appears more than once in the loaded chat | read again, then run |
| `not_agent_message` | agent-kakao did not send the last message | do it by hand |
| `message_not_found` | `reply` / `react`: no loaded message fits `--to-text` (and `--sender`, `--date`, `--time`) | `read` shows what is loaded, `history` loads more. Several fits are not an error: they come back as `ambiguous` with `candidates` |
| `reply_unavailable` | the menu has no 답장 (open chats offer 댓글); nothing was sent | do it in KakaoTalk |
| `reply_unverified` | the reply bar did not show the target; nothing was sent | check the window, run again |
| `react_unavailable` | no enabled 리액션 (your own chat has none), the picker was not identified in time, or it lacks that kind | read the error message |
| `react_not_found` | `--remove`: you have no reaction on that message | check KakaoTalk |
| `react_remove_unavailable` | `--remove`: other people or several kinds are on it, so your chip cannot be told apart | take it off in KakaoTalk |
| `react_unsupported` | this backend cannot react; nothing changed | do it in KakaoTalk |
| `menu_not_found`, `menu_unexpected` | a menu did not open or did not look as expected; nothing was clicked | check light theme and 100% scale. An edit may target a message that is too old. See `AGENT_KAKAO_DEBUG` below |
| `safe_mode` | safe mode (or strict) refuses that command | if needed, a person runs `agent-kakao safe-mode off` in a terminal |
| `tool_not_in_profile` | the MCP server runs a smaller profile (`--tools read` or `send`, or `mcp_tools`) | start it with `--tools all` if the agent needs that tool |
| `leave_cap` | `leave-channels` asked for more rooms than `leave_channels_max`; nothing was left | ask for that many or fewer per run, or raise the setting |
| `experimental` | an experimental command is off (`channels`, `leave --channel`, `leave-channels`) | set `"experimental": true` and watch the screen |
| `kakao_not_responding` | Windows: KakaoTalk did not answer for 15 s; nothing was sent | wait until it responds (or restart it), run again |
| `focus_failed` | another window came to the front; nothing was typed or clicked | close or minimize it, run again |
| `paste_mismatch` | the pasted text differed; nothing was sent | run again |
| `clipboard_has_non_text` | an image or file is on the clipboard | clear it or copy some text, run again |
| `not_approved` | the approve dialog was declined or timed out (2 min) | ask the person again |
| `too_long` | over `max_chars`, signature included | shorten it. It is never split |
| `file_rejected` | KakaoTalk cannot open the file; nothing was sent | convert it or send it by hand |
| `not_a_photo` | `photo`: the last message is not a photo | look with `screenshot` |
| `files_disabled` | the downloads listing is off (`"files": false`) | set `"files": true` or remove the line |
| `kakao_not_running` | no KakaoTalk main window (`카카오톡` / `KakaoTalk`). A UI language other than Korean or English also gives this | start KakaoTalk and sign in |
| `unsupported_platform` | neither Windows nor macOS | run it with KakaoTalk for Windows or macOS |
| `unsupported_on_macos` | the command is not available on macOS yet | see [Limits](#limits). Do not work around it |
| `click_blocked` | macOS `full` / `photo`: the target was covered or off the window, also after the chat was raised and tried once more; nothing was clicked | uncover the chat window, run again |
| `screen_locked` | the screen is locked or there is no GUI session (macOS: SSH login, login window; Windows: secure desktop); nothing was done | unlock (or use the desktop session), run again |
| `no_accessibility` | the app that runs the command lacks Accessibility | turn it on in System Settings → Privacy & Security → Accessibility, then restart the app |
| `no_screen_recording` | macOS `screenshot` / `photo`: no Screen Recording permission | turn it on in System Settings → Privacy & Security → Screen Recording |
| `sent: "unknown"` | the send could not be confirmed; it may have gone through | do not resend. Check KakaoTalk or read the room, or run `send-result <op-id>` if you gave `--op-id` |
| a selftest `warning` in `status` | KakaoTalk changed since the last passing selftest, or it never ran | a person runs `agent-kakao selftest me` and watches it |

For an unknown menu, set `AGENT_KAKAO_DEBUG` to a folder and run again. Screenshots of the menu are saved there for an issue.

```powershell
$env:AGENT_KAKAO_DEBUG = "C:\kakao-debug"
```

## Limits

- **Korean UI.** Dates and times are parsed in Korean format (`2026년 11월 29일`, `오후 2:01`), and drafts are detected by the Korean placeholders. With another UI language, date-based commands find nothing and sends stop with `input_not_empty`.
- **Display (Windows).** Pixel-based commands (edit, delete, room actions, photos) are tuned for the default light theme at 100% scale.
- **Clipboard (Windows).** Reads pass through the clipboard. With clipboard history or sync on, chat text lands there (`doctor` warns). Only plain text is restored.
- **Clipboard (macOS).** Only `send-file` uses it. Plain text is restored, but an image, rich text or files on it are lost, and clipboard managers and Universal Clipboard may record the file reference.
- **Read receipts.** Opening a room marks it read. `unread` and `room` do not open rooms, and `recent` leaves closed rooms closed by default. `channels`, `leave --channel` and `leave-channels` open each channel room. `send --dry-run` still reads the room, opening it if closed.
- **Loaded messages.** `read` sees what the window has loaded (about 10 messages when it opens); `history` loads more. KakaoTalk copies about 500 characters of a long message; `full` opens the rest.
- **Received photos** stay in KakaoTalk's encrypted cache, which is not decrypted. Save them in KakaoTalk; then `files` lists them.
- **Saving a chat (`history_export`, Windows).** Once on, KakaoTalk's save dialog remembers the folder, so saving a chat yourself also starts in `~/.agent-kakao/saved-chats`. The file is the whole chat in plain text and is deleted right after reading. `export_leftover` in the result lists any file that could not be deleted, and where a failed save may have put one; delete those yourself. The next `history` also deletes leftovers. Only files named the agent-kakao way (`agent-kakao-export-` and 32 hex digits) and one the save dialog wrote during that run are deleted. A saved chat holds only what this PC has, so `complete` stays `false`.
- **Same titles.** Rooms are matched by exact title. Rename rooms that share one.
- **Channel rooms** do not show up in the chat-list search. Channel commands reach them through the 채널 filter and need `"experimental": true`.
- **Edit and delete** work only on the room's last message, and only when agent-kakao sent or edited it last. "Delete for everyone" is offered by KakaoTalk for about 5 minutes and has not been tested with another person yet.
- **Reply and react** work on macOS and Windows. On Windows the target's text must appear only once in the loaded chat (checked on KakaoTalk 26.10.0.5364, Windows 11). A sent reply is never edited or unsent. `react --remove` works only when the who-reacted list shows one kind with one person, you. Open chats may offer 댓글 instead of 답장, and your own chat has no 리액션.
- **macOS.**
  - `leave`, `channels`, `leave --channel` and `leave-channels` return `unsupported_on_macos`. Leave rooms in KakaoTalk itself.
  - `screenshot` and `photo` need the Screen Recording permission for the app that runs the command.
  - `room`: mute toggles both ways, pin only pins. Unpinning is refused (`not_supported`); unpin in KakaoTalk. Read on a room with nothing unread presses nothing and returns `already_read: true`. Read on an unread room and hide are not checked on a real room yet. Your own chat cannot be hidden (`menu_not_found`).
  - Most commands run while KakaoTalk is in the background or on another Space. A chat window that is not focused on another Space cannot be seen, so the room is re-opened from the chat list when needed.
  - `full`, `photo` and `send-file` bring KakaoTalk to the front for a moment. If it is on another Space, the screen may switch there and back.
- **Updates.** A KakaoTalk update that changes windows or menus can break it. `status` warns when KakaoTalk changed since the last passing `selftest`.

## How it works

agent-kakao drives the desktop app the way a person would. It has no model inside; your agent decides. The backend rules are in the [backend protocol](BACKEND.md).

### Windows

- **Finding rooms.** Chat windows are found by Win32 window class and exact title. A closed room is opened by typing its title into the chat-list search (`auto_open`).
- **Reading.** Ctrl+A and Ctrl+C are posted to the chat list, which copies `[name] [time] text` lines. They are parsed and merged into a local JSONL log. No focus is needed.
- **Saving a chat (`history_export`).** Ctrl+S opens KakaoTalk's save dialog; the chat is saved to `~/.agent-kakao/saved-chats`, read and deleted at once. The first line must name the room, and the end must continue into what the window shows.
- **Sending.** The text is pasted into the input box with real keys and sent with Enter only when the box matches. The room is read again to confirm.
- **Menus.** Edit, delete, mark read, mute, pin, hide and leave live only in right-click menus that are not in the accessibility tree. Bubbles, chat-list rows and menu items are found by pixels and pressed with the real mouse. The room is checked by exact title before anything changes; anything unrecognised stops the command without a click.
- **Media.** `screenshot` uses PrintWindow; `photo` opens KakaoTalk's photo viewer and captures it. Received files are read from KakaoTalk's download folder.

### On macOS

The Accessibility API does the work. Rooms are found by window title or the chat list, messages are read from the message table, and text is set into the input box and sent with its send button. Every send is read back. Your own messages read with the sender `(나)`, a file as `파일: <name>` and a photo as `사진`. How `send-file`, `full` and `photo` work is in [macOS differences](BACKEND.md#macos-differences); the findings are in [MACOS_NOTES.md](MACOS_NOTES.md).

### What takes the mouse and focus

A lock lets one command drive KakaoTalk at a time. Others wait in line up to `lock_wait_s` (60 s by default), then fail with `busy`.

| Windows | Commands |
|---|---|
| No focus needed (fine while you work) | `read`, `history` (default), `recent`, `missed`, `digest`, `search`, `todos`, `stats`, `export`, `style`, `files`, `screenshot`, `status` |
| Takes the mouse or focus for seconds | `send` (~0.5 s), `send-file`, `edit` and `unsend` (~2 s), `reply`, `react`, `full`, `photo`, `room`, `unread`, `leave`, `history` with `history_export`, opening a closed room |
| Takes it for minutes (run when the PC is idle) | `channels`, `leave-channels`, leaving with `--full-backup` |

- Leave the mouse and keyboard alone while these run. Typing during `send` stops it.
- On Windows, `reply` and `react` use the right-click menu with the real mouse and keys and can take tens of seconds. The target must be within 6 pages of the bottom, and menu labels are read with Korean Windows OCR, so they need OCR installed ([details](BACKEND.md#windows-reply-and-react)).
- On macOS, `reply` and `react --type` use Accessibility actions only. If a menu does not open, KakaoTalk is brought to the front once and the menu tried again.
- On macOS, `full`, `photo` and `react --remove` bring KakaoTalk to the front and click once with the real mouse. Keys typed meanwhile land in the chat's input box.
