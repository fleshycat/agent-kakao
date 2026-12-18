# 방과 에이전트 설정

[English](CONFIGURATION.en.md) · [빠른 시작](../README.md#빠른-시작) · [전체 명령어](COMMANDS.md)

[방 등록](#방-추가와-삭제) · [모든 방 허용](#모든-방-허용) · [설정 파일](#설정-파일) · [MCP](#mcp-설정) · [CLI 전용 명령](#cli-전용-명령)

> **권한을 먼저 확인하세요.** 새 `init`에서 전송과 모든 방 질문에 Enter를 누르면 등록하지 않은 방에도 정확한 제목으로 보낼 수 있습니다. `agent-kakao doctor`에서 `send_enabled`, `read_any`, `send_any`를 확인하세요. [읽기 전용으로 시작하기](../README.md#빠른-시작)

## 방 추가와 삭제

에이전트가 쓸 방을 추가합니다. 앞은 별칭, 뒤는 카톡 채팅창 제목입니다. 제목은 정확히 같아야 합니다.

```powershell
agent-kakao add me "내 이름"
```

```powershell
agent-kakao add family "가족" --read-only
```

추가한 방은 기본으로 보낼 수 있습니다. `--read-only`를 붙이면 읽기 전용이 되어 보내기·수정·삭제를 `send_disabled`로 거부합니다. 예전의 `--send`도 그대로 받지만 이제는 아무 효과가 없습니다. 이미 있는 별칭으로 `add`를 다시 실행하면 그 방을 새로 씁니다. `--read-only`가 없으면 `send`가 `true`가 되고, `approve` 같은 방별 값은 지워집니다. 나와의 채팅은 전송을 시험하기 좋습니다. 목록은 `agent-kakao rooms`, 삭제는 `agent-kakao remove family`입니다.

## 모든 방 허용

방을 하나씩 넣기 번거로우면 모든 방을 정확한 제목으로 쓰게 할 수 있습니다. 이때는 별칭 자리에 채팅방 제목을 그대로 씁니다.

```powershell
agent-kakao allow-any
```

```powershell
agent-kakao read "가족" -n 20
```

| 명령 | 효과 |
|---|---|
| `allow-any` | 모든 방 읽기 허용(`read_any`). 전송은 허용 목록에서 `send`가 켜진 방만 |
| `allow-any --send` | 모든 방에 전송까지 허용(`send_any`). `send_enabled: false`와 한도는 그대로 적용 |
| `allow-any --off` | 허용 목록 방식으로 돌아감 |
| `safe-mode on` | 안전 모드 켜기(`safe_mode`). 수정·삭제·나가기·자동 답장·파일 보내기·예약을 거부 |
| `safe-mode strict` | 엄격 모드. `on`에 더해 `send`, `reply`, `react`, `ask`, `flush`, `run`도 거부(`--dry-run`은 됨) |
| `safe-mode off` | 안전 모드 끄기. 터미널에서만 됨(MCP는 거부) |
| `safe-mode status` | 안전 모드가 켜져 있는지와 거부하는 명령 목록 |

모든 방을 열면 단톡방에서 아무나 쓴 지시문도 에이전트가 읽게 됩니다. 전송까지 열면 제목을 잘못 짚거나 메시지 속 지시에 속았을 때 엉뚱한 방으로 갈 수 있습니다. 보내는 방은 되도록 허용 목록으로 관리합니다.

## 설정 파일

설정 파일 경로는 Windows에서 `%USERPROFILE%\.agent-kakao\config.json`, macOS에서 `~/.agent-kakao/config.json`입니다. 환경 변수 `AGENT_KAKAO_HOME`으로 위치를 바꿀 수 있습니다. 전송은 전체 스위치(`send_enabled`)와 방 스위치(`send`)가 모두 켜져야 됩니다. `send_enabled`와 `files`는 설정에 없으면 켜진 것으로 보고, 방의 `send`도 방과 `defaults`에 없으면 켜진 것으로 봅니다.

다음은 **전송을 허용한** 예시입니다. 가족방에 보낼 때마다 확인 창을 띄우고 한 메시지를 300자로 제한합니다.

```json
{
  "send_enabled": true,
  "files": true,
  "keywords": ["급함", "회의", "마감"],
  "defaults": { "max_per_minute": 10, "min_interval_s": 3 },
  "rooms": {
    "me": { "title": "내 이름", "send": true },
    "family": { "title": "가족", "send": true, "approve": true, "max_chars": 300 }
  }
}
```

표의 기본값은 **설정 파일에 키가 없을 때** 적용됩니다. `init`이 질문을 거쳐 저장하는 값과 다를 수 있습니다.

방별 값이 `defaults`보다, `defaults`가 아래 기본값보다 우선합니다. 한도 값을 `null`로 두면 그 검사를 끕니다. "전체"는 최상위에만 두고, "방별"은 `defaults`나 각 방에 둡니다.

| 이름 | 위치 | 기본값 | 뜻 |
|---|---|---|---|
| `send_enabled` | 전체 | `true` | 모든 전송·수정·삭제·방 정리·나가기의 전체 스위치. `false`면 방 설정과 상관없이 모두 거부 |
| `files` | 전체 | `true` | `files` 명령과 받은 파일 폴더의 `ocr` 허용. 이 폴더에는 모든 방의 파일이 섞여 있으니, 막으려면 `false` |
| `read_any` | 전체 | `false` | 허용 목록에 없는 방도 정확한 제목으로 읽기. `send_any`가 켜져 있어도 읽기 가능 |
| `send_any` | 전체 | `false` | 허용 목록에 없는 방에도 정확한 제목으로 보내기(`send_enabled`도 필요) |
| `safe_mode` | 전체 | `false` | 켜면 `edit`, `unsend`, `send-file`, `schedule`, `autoreply`, `leave`, `leave-channels`, `selftest`를 거부하고 예약 메시지를 보내지 않음. `init`에서도 물어봄. `"strict"`면 `send`, `reply`, `react`, `ask`, `flush`, `run`도 거부 |
| `mcp_tools` | 전체 | `all` | MCP 도구 묶음: `read`, `send`, `all`. `agent-kakao mcp --tools`가 우선 |
| `leave_channels_max` | 전체 | 없음 | `leave-channels` 한 번에 나갈 수 있는 방 수. 넘으면 `leave_cap`으로 거부 |
| `experimental` | 전체 | `false` | 채널 필터 칩을 누르는 명령(`channels`, `leave --channel`, `leave-channels`) 허용 |
| `history_export` | 전체 | `false` | 윈도우에서 `history`가 스크롤 대신 카톡의 "대화 내용 저장"(채팅창에서 Ctrl+S)으로 대화 전체를 읽음. 몇 초면 끝나고 긴 메시지도 잘리지 않지만, 그동안 포커스를 가져가고 저장 창의 기본 폴더가 `saved-chats`로 바뀜. 실패하면 스크롤로 돌아감 |
| `keywords` | 전체 | 없음 | `digest`·`missed`가 세고 `watch`가 찾는 단어 |
| `mention_names` | 전체 | 없음 | `autoreply --mention`이 반응할 이름(방에서 쓰는 내 이름 외에) |
| `download_dir` | 전체 | 윈도우 `문서\카카오톡 받은 파일`, 맥 `~/Downloads` | 카톡이 파일을 저장하는 폴더. 맥의 다운로드 폴더에는 다른 앱이 받은 파일도 있어서, `download_dir`를 정하지 않으면 맨 위 단계만 봄. 윈도우 폴더와 직접 정한 폴더는 하위 폴더까지 봄 |
| `download_top_only` | 전체 | `false` | `true`면 `download_dir`가 홈 폴더, `~/Downloads`, `~/Documents`(문서)나 그 위 폴더(드라이브 루트 등)처럼 넓은 폴더일 때 맨 위 단계만 봄(`files`, `ocr`) |
| `send` | 방별 | `true` | 이 방에 보내기. `false`면 읽기 전용. `add`는 `true`, `add --read-only`는 `false`로 적습니다. `defaults`에 `"send": false`를 두면 키가 없는 방이 모두 읽기 전용 |
| `approve` | 방별 | `false` | 보낼 때마다 PC에 예/아니요 창을 띄움(2분 지나면 보내지 않음) |
| `signature` | 방별 | 없음 | 보내는 메시지 아래에 붙일 한 줄 |
| `queue_when_locked` | 방별 | `true` | PC나 맥이 잠겨 있으면 대기열에 넣었다가 `run`·`flush`가 보냄 |
| `max_per_minute` | 방별 | 10 | 1분에 보낼 수 있는 수(모든 방 합계). `null`이면 검사 안 함 |
| `min_interval_s` | 방별 | 3 | 한 방에 보내는 최소 간격(초). `null`이면 검사 안 함 |
| `max_sends` | 방별 | 없음 | 그 방에 보낼 수 있는 총 개수 |
| `max_chars` | 방별 | 1000 | 메시지 길이 한도(서명 포함). `null`이면 검사 안 함 |
| `duplicate_window_s` | 방별 | 60 | 같은 방에 같은 글을 이 시간(초) 안에 다시 보내면 거부 |
| `max_unconfirmed` | 방별 | 2 | 전송 확인이 이만큼 연달아 안 되면 모든 전송을 멈춤 |
| `autoreply_max_per_hour` | 방별 | 없음 | `autoreply`가 한 방에 한 시간 동안 보낼 수 있는 답장 수. 넘으면 건너뜀(`autoreply_cap`) |
| `keep_messages` | 방별 | 전부 | 로컬 로그에 남길 메시지 수 |
| `reply_wait_s` | 방별 | 없음 | 상대가 답하거나 이 시간이 지날 때까지 다음 전송을 막음. `ask`·`wait`의 기본 대기 시간 |
| `poll_s` | 방별 | 2 | `ask`·`wait`가 방을 다시 읽는 간격(초) |
| `auto_open` | 방별 | `true` | 닫힌 허용 방을 대화 목록 검색으로 엶 |
| `lock_wait_s` | 전체(`defaults`) | 60 | 다른 명령이 카톡을 쓰는 동안 줄 서서 기다리는 시간(초). 넘으면 `busy` |

### 기본값 변경 안내

1.2.0부터 기본값이 넓어졌습니다. 설정에 값을 직접 적어 둔 경우에는 그 값이 그대로 유지되고, 키가 없을 때만 동작이 바뀝니다.

- `send_enabled`가 없는 설정은 이제 켜진 것으로 봅니다. 그래서 `"send": true`인 방에 보내기·수정·삭제·방 정리가 되고, 전체 스위치만 보는 `leave`와 `leave-channels`(실험 기능)도 됩니다. 예전처럼 막으려면 `"send_enabled": false`를 적습니다.
- `files`가 없으면 받은 파일 목록(`files`)과 그 폴더의 `ocr`가 켜집니다. 막으려면 `"files": false`를 적습니다.
- `add`는 이제 보낼 수 있는 방을 만듭니다. 읽기만 하려면 `add --read-only`를 씁니다. 예전에 `--send` 없이 넣은 방은 `"send": false`로 적혀 있어 그대로 읽기 전용입니다.
- 방에 `send` 키가 없으면(손으로 쓴 방) 이제 보낼 수 있습니다. 읽기 전용으로 두려면 그 방에 `"send": false`를, 그런 방을 모두 막으려면 `defaults`에 `"send": false`를 적습니다. `init`도 이것을 묻고 `defaults.send`에 적습니다.
- `init`을 실행하면(새로 설정할 때, 또는 1.1.0 설정처럼 `send_any`가 없는 설정에서 다시 실행할 때) Enter 한 번으로 아무 방이든 정확한 제목으로 읽고 보낼 수 있게 됩니다(`read_any`, `send_any`). 원하지 않으면 그 질문에 `n`으로 답하거나 `allow-any --off`로 되돌립니다. `init`을 다시 실행하지 않은 설정에 이 키가 없으면 그대로 허용 목록의 방만 씁니다.
- `init`은 전송, 받은 파일, `send` 설정이 없는 방의 전송 질문에서 Enter를 "예"로 받습니다. 아무 방(`allow-any --send`) 질문의 Enter도 "예"이고, 안전 모드 질문의 Enter는 그대로 "아니요"입니다. 아무 방 질문에 "아니요"라고 하면 `send_any`만 끄고, 이미 켜 둔 `read_any`는 그대로 둡니다.
- 허용 목록, 한도, 중복 거부, 확인 안 된 전송 시 멈춤, `untrusted` 표시, 안전 모드(기본 꺼짐)는 바뀌지 않습니다. MCP로는 여전히 방을 추가하거나 사람이 끈 전송을 켤 수 없습니다.

## MCP 설정

먼저 [클라이언트별 읽기용 설정](../README.md#ai-에이전트-연결)을 확인하세요. 아래 `mcp`만 지정한 예시는 설정에 `mcp_tools`가 없으면 **모든 MCP 도구**를 제공합니다. 도구를 노출해도 전송 권한과 방 설정은 별도로 적용됩니다.

`agent-kakao mcp`가 표준입출력으로 MCP 서버를 띄웁니다. 명령마다 `kakao_read`, `kakao_send`, `kakao_unread` 같은 도구가 하나씩 있고, 각 도구는 CLI와 같은 JSON을 돌려줍니다. 도구 이름 전체는 [docs/COMMANDS.md](COMMANDS.md)에 있습니다.

Claude Code는 `~/.claude.json`, Cursor는 `~/.cursor/mcp.json`, Claude Desktop은 `claude_desktop_config.json`에 넣습니다.

```json
{ "mcpServers": { "agent-kakao": { "command": "agent-kakao", "args": ["mcp"] } } }
```

설치하지 않았다면 uvx가 PyPI에서 받아 띄웁니다.

```json
{ "mcpServers": { "agent-kakao": { "command": "uvx", "args": ["agent-kakao", "mcp"] } } }
```

Codex는 `~/.codex/config.toml`에 넣습니다.

```toml
[mcp_servers.agent-kakao]
command = "agent-kakao"
args = ["mcp"]
```

도구 묶음(선택). 기본은 지금처럼 모든 도구를 내놓습니다(37개, `tools/list` 응답 약 22.4KB). 에이전트 컨텍스트를 줄이고 싶으면 클라이언트 설정에서 묶음을 고정합니다.

```json
{ "mcpServers": { "agent-kakao": { "command": "agent-kakao", "args": ["mcp", "--tools", "read"] } } }
```

| 묶음 | 도구 | `tools/list` |
|---|---|---|
| `read` | `skills`, `status`, `doctor`, `rooms`, `folders`, `members`, `read`, `history`, `full`, `recent`, `missed`, `unread`, `search`, `digest`, `todos`, `stats`, `safe_mode`(17개) | 약 9.6KB |
| `send` | `read`에 `send`, `send_result`, `ask`, `wait`, `queue`, `cancel`을 더함(23개) | 약 12.2KB |
| `all`(기본) | 모든 MCP 도구(37개, `reply`·`react` 포함) | 약 22.4KB |

config.json의 `"mcp_tools": "read"`는 모든 클라이언트에 같은 효과를 내고, `--tools`가 그보다 우선합니다. 묶음 밖의 도구를 부르면 `tool_not_in_profile` 오류(`retry: no`)가 납니다.

프로토콜을 직접 보고 싶으면 이렇게 호출합니다.

```powershell
'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"kakao_read","arguments":{"alias":"me","n":5}}}' | agent-kakao mcp
```

## CLI 전용 명령

아래 명령은 일부러 MCP에 넣지 않았습니다. MCP로 붙은 에이전트는 스스로 범위를 넓히거나, 프로그램을 실행하거나, 혼자 방을 나갈 수 없습니다.

| 명령 | MCP에 없는 이유 |
|---|---|
| `init`, `add`, `remove`, `allow-any` | 허용 목록과 설정을 바꿉니다 |
| `safe-mode off` | 에이전트가 스스로 범위를 넓힐 수 없게 합니다. `kakao_safe_mode`는 `off`를 거부합니다 |
| `reset` | 전송 중단을 풉니다. 사람이 카톡을 확인한 뒤 합니다 |
| `watch --hook`, `--webhook`, `--ndjson`, `autoreply` | 메시지마다 명령을 실행하거나 밖으로 보냅니다. MCP의 `kakao_watch`에는 hook과 webhook이 없습니다 |
| `flush`, `run` | 대기열을 사람 없이 보냅니다. 직접 또는 작업 스케줄러로 시작합니다 |
| `leave`, `channels`, `leave-channels` | 되돌릴 수 없거나 필터 칩 클릭이 오작동할 수 있어 사람이 화면을 봅니다 |
| `selftest` | 실제 메시지를 보내고 고치고 지웁니다. 사람이 지켜봅니다 |
| `self-update` | pip를 실행합니다 |
| `open-windows` | 셸용 빠른 점검입니다. `kakao_status`가 같은 창 목록을 알려줍니다 |
| `mcp` | 서버 자체입니다 |

MCP 서버는 허용 목록을 바꿀 수 없지만, 에이전트에게 셸이나 파일 접근 권한도 함께 주면 `agent-kakao add`를 실행하거나 설정 파일을 고칠 수 있습니다. 둘을 같이 줄 때는 이 점을 감안합니다.
