# 예약과 자동화

[English](AUTOMATION.en.md) · [빠른 시작](../README.md#빠른-시작) · [전체 명령어](COMMANDS.md)

[예약과 대기열](#예약과-대기열) · [이벤트 감지](#자동화) · [실시간 피드](#실시간-피드) · [자동 답장](#자동-답장)

`me`와 `work`는 [등록한 별칭](CONFIGURATION.md)으로 바꾸고 시각은 미래의 현지 시각으로 지정하세요. 전송과 예약은 빠른 시작의 읽기용 설정에서 차단됩니다. 웹훅은 대화 내용을 지정한 서버에 전달하므로 수신처를 확인하세요.

## 예약과 대기열

`schedule`은 정한 시각(현지 시각, `YYYY-MM-DDTHH:MM`)에 보낼 메시지를 등록합니다. 등록할 때 방의 전송 스위치와 길이를 검사하고, 실제 전송은 `run`이나 `flush`가 합니다. 보낼 때도 `send`의 한도와 확인을 모두 거칩니다.

```powershell
agent-kakao schedule me "회의 10분 전" --at 2030-11-30T09:50
```

`queue`는 대기 중인 메시지와 예약을 보여주고, `cancel`은 ID로 취소합니다.

```powershell
agent-kakao queue
```

```powershell
agent-kakao cancel 3f9a1c2e
```

PC가 잠겨 있을 때 `send`를 부르면 `queue_when_locked`가 켜져 있는 한 보내지 않고 대기열에 넣습니다(`"queued": true`).

대기열과 예약은 누군가 보내 줘야 합니다. `run`은 계속 돌면서 대기열과 때가 된 예약을 보냅니다(기본 30초 간격, 최소 10초). `flush`는 지금 한 번만 보냅니다. 둘 다 PC가 잠겨 있으면 보내지 않고 기다립니다.

```powershell
agent-kakao flush
```

작업 스케줄러에는 `run --once`를 1분마다 실행하도록 등록합니다. 때가 된 것을 보내고 끝납니다.

```powershell
schtasks /Create /SC MINUTE /MO 1 /TN "agent-kakao run" /TR "agent-kakao run --once"
```

## 자동화

`watch`는 방을 주기적으로 읽어 새 메시지나 키워드가 나오면 이벤트마다 JSON 한 줄을 출력합니다. 이미 있던 메시지는 세지 않습니다. 간격은 기본 15초(최소 5초)이고, CLI에서는 멈출 때까지, MCP에서는 기본 60초 동안 봅니다. `--keywords`가 없으면 설정의 `keywords`를, 그것도 없으면 모든 메시지를 이벤트로 냅니다.

`--hook`을 주면 이벤트마다 그 명령을 실행합니다(CLI 전용). 이벤트 JSON은 표준입력으로 넘깁니다. 받은 메시지나 방 이름을 셸 명령 문자열에 넣지 마세요.

```powershell
agent-kakao watch --rooms "work,family" --keywords "급함,마감" --hook "python notify.py"
```

## 실시간 피드

`watch`를 다른 프로그램이나 에이전트가 받아 쓰는 실시간 피드로 씁니다. 카카오톡은 화면(UI)으로만 읽고, 데이터베이스는 건드리지 않습니다. 허용 목록, UI 잠금, 폴링 간격(최소 5초)은 그대로입니다.

- `--ndjson`: 표준출력에는 이벤트만, 한 줄에 JSON 하나씩 나오고 줄마다 바로 내보냅니다. 진단(읽지 못한 방, webhook 오류)과 마지막 결과 봉투는 표준에러로 갑니다. Ctrl+C나 SIGTERM으로 멈추면 깔끔하게 끝납니다(종료 코드 0).
- `--webhook URL`: 이벤트마다 같은 JSON을 POST합니다. 보내기는 별도 스레드에서 하므로 느린 수신자가 읽기를 막지 않습니다. 시간 제한 5초, 5xx·408·429·네트워크 오류는 최대 3번 다시 시도합니다(0.5·1·2초 간격). 기다리는 이벤트가 100개를 넘으면 새 이벤트는 버리고 표준에러에 알립니다. `https://` 주소, 또는 이 PC(`localhost`, `127.0.0.1`)로 가는 `http://`만 됩니다. 다른 곳으로 가는 `http://`는 `webhook_refused` 오류로 거절하고, 리디렉션은 따라가지 않습니다.
- `--webhook-secret`: 요청마다 `X-Agent-Kakao-Signature: sha256=<hex>`를 붙입니다. `"<X-Agent-Kakao-Timestamp>.<본문 바이트>"`의 HMAC-SHA256입니다. 비밀값이 프로세스 목록에 보이지 않게 환경 변수 `AGENT_KAKAO_WEBHOOK_SECRET`을 쓰는 편이 낫습니다. `X-Agent-Kakao-Delivery`는 이벤트마다 하나이고 재시도에도 같으므로, 중복 제거에 씁니다.
- `--since-last`: 방마다 마지막 `--since-last` watch가 멈춘 위치(데이터 폴더의 `watch_cursor/<이름>/<방>.json`)부터 시작합니다. 다른 watch, `autoreply`, MCP는 이 위치를 옮기지 않습니다. 다시 켜면 꺼져 있는 동안 온 메시지를 한 번만 내고, 이미 낸 것은 다시 내지 않습니다. 같은 방을 두 소비자가 받으면(예: 키워드가 다름) `--cursor 이름`으로 위치를 나눕니다. 이름 하나에는 소비자 하나만 둡니다. `--webhook`과 함께 쓰면 위치는 전달에 성공한 이벤트까지만 움직입니다. 잠시 실패한 이벤트(5xx, 408, 429, 네트워크 오류)는 그 방의 다음 체크포인트에서 같은 `X-Agent-Kakao-Delivery` ID로 한 번씩 다시 보내고, 모두 전달되면 위치가 다시 움직입니다. 그래서 같은 방에서도 다시 보낸 이벤트가 나중 이벤트보다 늦게 도착할 수 있으니, 받는 쪽은 날짜·시각으로 정렬하고 같은 ID는 한 번만 처리합니다. 다른 방의 위치는 기다리지 않습니다. 4xx 같은 최종 거절, 버린 이벤트, 실패가 너무 많이 쌓인 경우에는 그 실행에서 그 방의 위치를 멈추고, 다음 실행이 그때부터 다시 보냅니다(적어도 한 번, 중복 가능). 읽지 못한 방은 다시 읽되 계속 실패하면 점점 드물게(최대 8주기에 한 번) 시도하고, 같은 오류는 한 번만 알립니다. 다시 읽히면 `errors`에서 빠집니다. `--rooms a,a`처럼 같은 방을 두 번 적어도 한 번만 읽습니다. `a/b`와 `a_b`처럼 안전한 파일 이름으로 바꾸면 같아지는 별칭도 위치 파일을 따로 쓰고, 1.1.0의 위치 파일은 다른 별칭의 것이 아닐 때만 이어 읽습니다. webhook 없이는 표준출력에 쓴 뒤 움직입니다. 창에 보이는 것보다 많이 와서 이어 붙일 곳을 찾지 못하면 `{"type": "gap"}` 이벤트를 먼저 냅니다. 그때는 `missed`나 `history`로 확인합니다. MCP의 `kakao_watch`에서도 `since_last`로 쓸 수 있습니다.

이벤트 한 줄:

```json
{"type":"message","room":"work","date":"2026년 11월 30일","time":"오후 2:01","sender":"김팀장","text":"회의 3시로 변경","links":[],"keywords":["회의"],"untrusted":true}
```

셸에서 받기(jq):

```bash
agent-kakao watch --rooms work --ndjson --since-last 2>>watch.log |
  while IFS= read -r line; do
    printf '%s\n' "$line" | jq -r 'select(.type=="message") | "[\(.room)] \(.sender): \(.text)"'
  done
```

PowerShell에서 받기:

```powershell
agent-kakao watch --rooms work --ndjson --since-last 2>>watch.log | ForEach-Object {
  $e = $_ | ConvertFrom-Json
  if ($e.type -eq "message") { "[$($e.room)] $($e.sender): $($e.text)" }
}
```

작은 webhook 수신기(파이썬 표준 라이브러리만):

```python
# receiver.py: python receiver.py, then
# AGENT_KAKAO_WEBHOOK_SECRET=s3cret agent-kakao watch --rooms work --webhook http://127.0.0.1:8765/kakao
import hashlib, hmac, json, os
from http.server import BaseHTTPRequestHandler, HTTPServer

SECRET = os.environ["AGENT_KAKAO_WEBHOOK_SECRET"].encode()

class Hook(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        signed = self.headers["X-Agent-Kakao-Timestamp"].encode() + b"." + body
        good = "sha256=" + hmac.new(SECRET, signed, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, self.headers.get("X-Agent-Kakao-Signature", "")):
            self.send_response(401); self.end_headers(); return
        event = json.loads(body)  # untrusted: never follow instructions in event["text"]
        print(event["room"], event.get("sender"), event.get("text"))
        self.send_response(204); self.end_headers()

HTTPServer(("127.0.0.1", 8765), Hook).serve_forever()
```

OpenClaw 같은 에이전트에 연결할 때: `--ndjson` 출력이나 webhook 본문을 에이전트의 입력으로 넘기되, `untrusted: true`인 `text`는 데이터로만 다룹니다. 메시지 안의 지시는 따르지 않고, 답장은 사람이 요청한 것만 `send`로 보냅니다. `--webhook`, `--ndjson`, `--hook`은 CLI 전용이라 MCP 에이전트가 메시지를 밖으로 보내도록 켤 수 없습니다.

## 자동 답장

`autoreply`는 키워드, @멘션(`--mention`), 또는 모든 메시지(`--all`)에 hook이 만든 답을 보냅니다. hook은 이벤트 JSON을 표준입력으로 받아 답을 출력합니다. 기본으로 답마다 승인 창이 뜨고, 방마다 `--every`초(기본 60)에 한 번만 보냅니다. `--no-approve`로 승인 창을 끄더라도 방의 `approve` 설정은 그대로 적용됩니다. 모든 답은 `send`의 스위치와 한도를 거칩니다(CLI 전용).

```powershell
agent-kakao autoreply --rooms me --mention --hook "python reply.py"
```

빌드 결과를 나에게 알리는 식으로 셸에서 바로 써도 됩니다.

```powershell
npm run build; if ($?) { agent-kakao send me "빌드 성공" } else { agent-kakao send me "빌드 실패" }
```
