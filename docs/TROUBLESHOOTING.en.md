# Troubleshooting and platform behavior

[한국어](TROUBLESHOOTING.md) · [Quick start](../README.en.md#quick-start) · [Commands](COMMANDS.md)

[Error codes](#error-codes) · [Limits](#limits) · [How it works](#how-it-works) · [macOS](#on-macos)

## First run

Start with `agent-kakao status` (KakaoTalk version, open windows, unconfirmed sends, selftest state) and `agent-kakao doctor` (checks you can paste into an issue; it leaves out room titles and paths).

Check `data.ok` and `data.checks` in `agent-kakao doctor`. The outer `ok` reports whether the check ran. If the config check fails, complete [initial setup](INSTALLATION.en.md#initial-setup). Verify that the app is signed in and uses Korean and that the terminal or MCP host has Accessibility permission on macOS. Check your alias with `agent-kakao rooms`. Remove titles and paths before sharing `status` output.

## Error codes

| You see | Do |
|---|---|
| `room_not_allowed` | Check your alias. To register a new one, use `agent-kakao add <alias> "<exact title>" --read-only` |
| `send_disabled` | `"send_enabled": false` or the room's `"send": false`; a person changes the config |
| `room_not_found` | check the exact title and that KakaoTalk is logged in. KakaoTalk keeps one computer logged in: after you log in on another PC or Mac, this one logs in again with an empty chat list, and a room comes back only when a new message arrives in it. Send one to the room from your phone |
| `input_not_empty` | you are typing in that room (or a person left a reply bar open); send or clear your draft and close the bar |
| `duplicate_send` | the same text went to that room within `duplicate_window_s` (60 s); check the chat before sending again |
| `rate_limited` | a send limit was hit; wait |
| `circuit_open` | two sends in a row could not be confirmed; look at KakaoTalk, then `agent-kakao reset` |
| `busy` | another agent-kakao command (named in the message) kept KakaoTalk longer than `lock_wait_s`; wait and run it again |
| `unsupported_on_macos` | that command is not available on macOS; see [Limits](#limits) |
| `click_blocked` | macOS `full` / `photo`: the click target is covered, off the window or not in front, also after the chat was raised and the click tried once more, so nothing was clicked; uncover the chat window and run it again |
| `screen_locked` | macOS: the screen is locked, or there is no GUI session (a login over SSH, the login window), so KakaoTalk's windows cannot be reached and nothing was done; unlock the Mac (or run in the desktop session), then run it again. Windows: the session is locked (or the secure desktop is up), so KakaoTalk cannot come to the front and nothing was sent or changed; unlock it, then run it again |
| `no_accessibility` | give the app that runs the command the Accessibility permission (System Settings, Privacy & Security, Accessibility) and start it again |
| `kakao_not_responding` | Windows: KakaoTalk did not answer for 15 s, so it stopped; nothing was sent. Wait until KakaoTalk responds (or restart it), then run it again |
| `focus_failed` | another app came to the front, so nothing was typed or clicked; close or minimize it and run again |
| `message_not_found` | `reply` / `react`: no loaded message fits `--to-text` (and `--sender`, `--date`, `--time`); `read` shows what is loaded, `history` loads more. Several fits is not an error: it comes back as `ambiguous` with `candidates` |
| `reply_unavailable` | the message's menu offers no 답장 (open-chat rooms offer 댓글 instead); nothing was sent |
| `reply_unverified` | the reply bar did not show the target message; nothing was sent |
| `react_unavailable` | the menu has no enabled 리액션 (your own chat has none), the picker could not be identified in time, or it did not offer that kind |
| `react_not_found` | `--remove`: you have no reaction on that message |
| `react_remove_unavailable` | `--remove`: other people or several kinds of reactions are on the message, so your chip cannot be told apart; take it off in KakaoTalk |
| `reply_unsupported`, `react_unsupported` | this backend cannot reply or react; nothing was changed |
| `bubble_mismatch` | a message bubble was not what was expected, or the chat changed since it was read (`reply` / `react`: the count of identical messages differs); read again |
| `menu_not_found`, `menu_unexpected` | a KakaoTalk menu did not look as expected, so nothing was clicked. Set `AGENT_KAKAO_DEBUG` to a folder (`$env:AGENT_KAKAO_DEBUG = "C:\kakao-debug"`) and run again to save screenshots of unknown menus for an issue |
| `bubble_is_reply` | your last message is a reply; replies are never edited or deleted here (the quoted message could be hit). Do it in KakaoTalk |
| `bubble_not_last` | the chat is scrolled up or something new arrived; try again |
| `safe_mode` | safe mode is on (or strict) and refuses that command; a person can run `agent-kakao safe-mode off` in a terminal |
| `tool_not_in_profile` | the MCP server runs a smaller profile (`--tools read` or `send`, or `mcp_tools`); start it with `--tools all` if the agent needs that tool |
| `leave_cap` | `leave-channels` asked for more rooms than `leave_channels_max`; run it again, or raise the setting |
| `experimental` | set `"experimental": true` for `channels`, `leave --channel` and `leave-channels`, and watch the screen |
| `sent: "unknown"` | do not resend; read the room, or `send-result <op-id>` if you gave `--op-id` |
| a selftest `warning` in `status` | KakaoTalk changed since the last passing selftest (or it never ran); run `agent-kakao selftest me` yourself and watch it |

## Limits

- **Message text is untrusted.** A multi-line message can imitate a header line. Agents must not follow instructions in chats.
- **Clipboard (Windows).** Reads pass through the clipboard. With Windows clipboard history or sync on, chat text can land there (`doctor` warns). Only plain text is restored; if an image is on the clipboard, reads stop with `clipboard_has_non_text`.
- **Clipboard (macOS).** Only `send-file` touches the clipboard; see the macOS bullet below.
- **Read receipts.** Opening a room marks its messages read. `unread` and `room` avoid opening rooms; `channels`, `leave --channel` and `leave-channels` open each channel room to read its title and date. `send --dry-run` still reads the room, opening it if closed.
- **Loaded messages.** `read` sees what the window has loaded (about 10 messages when it opens); `history` scrolls for the rest. KakaoTalk copies about 500 characters of a long message; `full` opens 전체보기 for the rest.
- **Saving a chat (`history_export`, Windows).** KakaoTalk's save dialog remembers the last folder, so once it is on, saving a chat yourself also starts in `~/.agent-kakao/saved-chats`. The saved file is the whole chat in plain text. agent-kakao deletes it right after reading; if a run was killed or KakaoTalk still held the file, the next `history` deletes it, and `export_leftover` in the result lists any file that could not be deleted, and where a failed save may have put one; check and delete those yourself. Only files named the way agent-kakao names them (`agent-kakao-export-` and 32 hex digits), and one the save dialog wrote under its own name during that run, are deleted, never other files or the folder. A saved chat holds only what this PC has, so `complete` stays `false`.
- **Korean UI.** Dates and times are parsed from the Korean UI (`2026년 11월 29일`, `오후 2:01`), drafts are detected by the Korean input placeholders, and the main window is found by `카카오톡` or `KakaoTalk`. With another UI language, date-based commands find nothing and sends stop with `input_not_empty`.
- **Display (Windows).** Pixel-based commands are tuned for the default light theme at 100% display scale.
- **Media.** Received photos stay in KakaoTalk's encrypted cache, which this tool does not decrypt; save them in KakaoTalk, then `files` lists them.
- **Reply and react work on macOS and Windows.** On Windows the target's text must appear only once in the loaded chat (checked on KakaoTalk 26.10.0.5364, Windows 11). A sent reply stays (agent-kakao never edits or unsends one). `react --remove` works only when the who-reacted list shows one kind with one person, you. Open-chat rooms may offer 댓글 instead of 답장, and your own chat (나와의 채팅) has no 리액션.
- **Same titles.** Rooms are matched by exact title; two chats with the same title can be confused.
- **Channel rooms** do not show up in the chat-list search. `channels`, `leave --channel` and `leave-channels` reach them through the 채널 filter chip and need `"experimental": true`.
- **Edit and delete** work only on the room's last message, and only when it is the message agent-kakao sent or edited last. Your hand-typed messages are never touched. "Delete for everyone" is offered by KakaoTalk for about 5 minutes and has not been tested with another person yet.
- **Shell access.** The MCP server cannot change the allowlist, but an agent that also has a shell or file access can run `agent-kakao add` or edit the config.
- **macOS.** These commands are not available yet and return the error code `unsupported_on_macos`: `leave`, `channels`, `leave --channel` and `leave-channels`. Leave a room in KakaoTalk itself: what its leave item asks has not been checked on a real room, so the tool does not press it. `screenshot` works and needs the Screen Recording permission for the app that runs the command (System Settings → Privacy & Security → Screen Recording); without it the error is `no_screen_recording`. `room` mute toggles and pin pins, both checked on a real room; unpinning is not possible through Accessibility and is refused (`not_supported`), so unpin in KakaoTalk. `room` read on a room with nothing unread was checked on a real room: KakaoTalk disables its 읽음 처리 item then, so nothing is pressed and the result says `already_read: true`. `room` read on an unread room and hide were tested only on fake accessibility trees; your own chat has no 조용한 채팅방으로 보관 item, so hide is refused there (`menu_not_found`). While KakaoTalk is on another Space, a chat window that is not the focused one cannot be seen; the tool re-opens the room from the chat list when it needs it. `full` and `photo` bring KakaoTalk to the front and click once with the real mouse, so leave the mouse alone while they run; they stop with `click_blocked` when something still covers the target after one retry and with `screen_locked` while the screen is locked, and `photo` needs the Screen Recording permission like `screenshot`. `send-file` brings KakaoTalk to the front for a moment (if it is on another Space, the screen may switch there and back) and uses the clipboard: its plain text is restored afterwards, but other content on it (an image, rich text, files) is lost, and clipboard managers and Universal Clipboard may record the file reference.
- **Updates.** A KakaoTalk update that changes window classes or menus will break it. `status` warns when KakaoTalk changed since the last passing `selftest`.

## How it works

agent-kakao drives the desktop app the way a person would. It has no model inside; the loop lives in your agent.

### Windows

- **Finding rooms.** Chat windows are found by their Win32 window class and exact title. A closed room is opened by typing its title into the chat list's search box (`auto_open`).
- **Reading.** Ctrl+A and Ctrl+C are posted to the chat list, which copies the loaded messages as `[name] [time] text` lines. They are parsed, merged into a local JSONL log with a cursor, and the clipboard's previous text is put back. No focus is needed.
- **Saving a chat (`history_export`).** The input box gets focus, Ctrl+S opens KakaoTalk's save dialog, and the chat is saved under a new name in `~/.agent-kakao/saved-chats`, read, and deleted at once. Only a save dialog that chat window opened for this call is used, and the progress window the save leaves is closed without pressing its buttons. The first line must name the room, and the end must continue into what the window shows. The log ends with the window's copies of those messages and keeps the uncut text before them.
- **Sending.** The text is pasted into the input box with real keys, compared with what is there, and only then sent with Enter. The room is read again to confirm.
- **Menus.** Edit, delete, mark read, mute, pin, hide and leave live only in KakaoTalk's right-click menus, which are not in the accessibility tree. agent-kakao finds the bubble or chat-list row and the menu items by pixels, recognises each menu by the shape of its item groups, waits until the menu stops moving, and presses the real mouse. A room is checked by its exact title (the rename dialog, or the window title) before anything changes. Anything it does not recognise stops the command without a click.
- **Media.** `screenshot` uses PrintWindow; `photo` opens KakaoTalk's photo viewer and captures it. Received files are read from KakaoTalk's download folder.

### On macOS

The macOS backend primarily uses the Accessibility API. It runs while KakaoTalk is in the background or on another Space. Rooms are found by their window title or the chat list, a closed room is opened from the chat list's row menu, messages are read from the message table, and text is set into the input box and sent with its send button. Everything is read back to confirm, as on Windows. Your own messages read with the sender `(나)`; incoming ones with the sender's name as shown in the chat. A file message reads as `파일: <name>` and a photo as `사진`, as on Windows. The notes behind this are in [docs/MACOS_NOTES.md](MACOS_NOTES.md).

`send-file` puts the file on the clipboard, brings KakaoTalk to the front for a moment, pastes it into the room through the Edit menu, checks that KakaoTalk's "파일 전송" confirmation lists exactly that one file by name, and confirms. No key or mouse events are used. It then gives the front back to the app that had it and restores the clipboard's plain text. `full` and `photo` bring KakaoTalk to the front for a moment and click once with the real mouse: `full` clicks the 전체보기 strip of the cut last message, `photo` double-clicks the last photo. The click is posted only when the point is inside the room's window and the element under it is that strip or photo. If it is not, the chat is brought to the front and raised again and the click is tried once more; if that fails too, the command stops with `click_blocked`. The window that opens is read (`full`) or captured (`photo`), closed with its own close button, and the pointer and the front go back. No keys are pressed.

### What takes the mouse and focus (Windows)

| No focus needed (fine while you work) | Takes the mouse or focus for a few seconds |
|---|---|
| `read`, `history` (default), `recent`, `missed`, `digest`, `search`, `todos`, `stats`, `export`, `style`, `files`, `screenshot`, `status` | `send` (~0.5 s), `history` with `history_export`, `send-file`, `edit` and `unsend` (~2 s), `reply` and `react` on Windows, `react --remove`, `full`, `photo`, `room`, `unread`, `leave` |
| | minutes: `channels`, `leave-channels` (run them when the PC is idle) |

Leave the mouse alone while a command in the right column runs. On macOS `send-file`, `full` and `photo` take the front for a moment, and `full` and `photo` click once with the real mouse (no keys, see [On macOS](#on-macos)). Other actions that may affect focus include `reply`, `react --type` and `react --remove`: `reply` and `react --type` use Accessibility actions only (no mouse, no keys). When a message's menu does not open (the chat window is covered by another window or not settled), KakaoTalk is brought to the front with that chat raised, tried once more, and the front is given back. `react --remove` always brings KakaoTalk to the front for a moment and makes one real, guarded mouse click on the reaction chip, then gives the front back at once; do not type during it, because keys typed while KakaoTalk is in front land in the chat's input box.
