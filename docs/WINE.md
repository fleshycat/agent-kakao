# 리눅스에서 Wine 카카오톡 팝업 감지하기

이 체크아웃의 실험 기능입니다. 리눅스에서 `listen`을 실행하면 카톡을 열거나 키를 보내지 않고 새로 나타난 팝업 후보를 관찰합니다. 창의 포커스와 클립보드를 바꾸지 않고, 대화 기록이나 로그인 정보를 저장하지 않습니다. 카톡이 꺼져 있으면 기다렸다가 실행을 감지합니다.

## 1. 리눅스에서 신호만 받기

카톡을 실행하는 사용자와 같은 X11 데스크톱에서 저장소 루트를 열어 실행합니다. Python 3.11 이상과 시스템의 libX11이 필요합니다.

```sh
python3 -m agent_kakao.cli listen --duration 60
```

`--duration`을 빼면 중지할 때까지 실행합니다. Ctrl+C 또는 SIGTERM으로 중지합니다. 리눅스의 기본 소스는 `x11`입니다. 이 모드에는 Windows Python이 필요 없습니다.

| 출력 위치 | 내용 |
|---|---|
| 표준 출력 | 팝업 후보마다 JSON 한 줄. 방 이름, 발신자, 본문, 창 제목이 없습니다. |
| 표준 오류 | 시작과 실행 상태 변화 시 `status`, 약 10초 간격의 `heartbeat`, 오류와 종료 시 `summary` |

```json
{"type":"status","source":"x11","running":true}
{"type":"popup","source":"x11","timestamp":"2026-12-17T00:00:00.000+00:00","untrusted":true}
```

**`running`은 카카오톡 프로세스가 관찰된다는 뜻입니다.** 로그인 화면에서도 참이 됩니다. `popup`은 작은 창이 나타났다는 신호입니다. 윈도우에서는 항상 위에 뜨는 창만 알림으로 봅니다. 리눅스(X11)에서는 그 구분을 할 수 없어서 카카오톡의 메뉴, 이모티콘 선택 창, 툴팁도 `popup`으로 나올 수 있습니다. Flatpak처럼 프로세스 번호가 분리된 환경의 Wine이나 Wine의 Wayland 드라이버에서는 `running`이 참이어도 `popup`이 나오지 않습니다. 메시지 건수나 로그인 성공 여부는 이 값으로 판단할 수 없습니다. 방 이름과 본문은 읽지 않습니다. 윈도우용 카카오톡 26.10은 알림의 글자를 직접 그리므로 표준 컨트롤에서 읽을 수 있는 본문도 없습니다. X11에서 여러 Wine 환경을 동시에 실행하면 같은 사용자의 다른 카톡 창도 감지될 수 있습니다.

## 2. Wine 안에서 감지하기

Windows Python을 카톡과 같은 Wine 환경에서 실행하면 `win32` 소스가 카카오톡 프로세스의 창 표시 이벤트를 관찰합니다. 리눅스와 Wine 두 명령을 동시에 연결하면 같은 팝업이 두 번 전달될 수 있으므로 한 경로만 선택하세요.

[Python 공식 Windows 배포본](https://www.python.org/downloads/windows/)의 64비트 embeddable ZIP을 신뢰할 수 있는 위치에 풀고, 그 안에 있는 `python.exe`의 리눅스 절대 경로를 지정합니다. 이 체크아웃의 `build/wine-python/python.exe`에 풀었다면 첫 줄을 생략할 수 있습니다. 일반 Wine 환경을 쓰면 `WINEPREFIX`는 기본값인 `~/.wine`입니다. 별도 환경이라면 카톡 바로가기와 동일하게 설정하세요.

```sh
export AGENT_KAKAO_WINE_PYTHON="$HOME/win-python/python.exe"
./tools/wine-agent-kakao listen --duration 60
```

이 실행기는 저장소의 소스와 Windows Python을 연결합니다. Wine은 지정한 환경을 초기화하거나 갱신할 수 있습니다. 실행기는 카톡을 실행하거나 로그인하지 않습니다. `./tools/wine-agent-kakao mcp --tools read`로 조회용 MCP도 따로 실행할 수 있습니다. 기존 MCP의 대화 조회 동작은 여전히 카톡 창을 열거나 읽음 처리할 수 있습니다.

## 3. 로컬 자동화에 연결하기

기본값은 로컬 출력뿐입니다. `--webhook`을 명시하면 표준 출력과 같은 JSON만 지정한 주소로 POST합니다. 수신 프로그램이 실행 중일 때만 다음 예시를 사용하세요.

```sh
python3 -m agent_kakao.cli listen --webhook http://127.0.0.1:8765/kakao
```

외부 주소는 HTTPS가 필요합니다. `AGENT_KAKAO_WEBHOOK_SECRET` 환경 변수를 설정하면 [기존 webhook 서명 방식](AUTOMATION.md#실시간-피드)으로 서명합니다. 재시도 중복은 `X-Agent-Kakao-Delivery`로 구분합니다. 메모리 대기열과 재시도 횟수에 한도가 있고 디스크에 재전송용 원본을 저장하지 않습니다.

상시 사용하려면 그래픽 세션이 유지되고 절전 모드로 들어가지 않아야 합니다. 화면 잠금, 트레이 숨김, 알림 끄기, 여러 알림 묶음, 팝업 재사용, 세션 종료 때는 신호가 빠질 수 있습니다. 창을 다시 열거나 읽음 처리해 누락분을 채우지 않습니다. X11 창 속성이나 프로세스 이름만으로 앱의 진위를 보장할 수 없으므로 팝업을 근거로 자동 발송이나 권한 변경을 실행하지 마세요.

## 4. 터미널을 닫아도 현재 세션에서 실행하기

Ubuntu의 그래픽 세션에서 다음 명령으로 신호 전용 감지기를 임시 사용자 서비스로 실행할 수 있습니다. 상태와 팝업 발생 시각은 사용자 저널에 기록됩니다. 카톡 로그인이나 외부 전송은 수행하지 않습니다.

```sh
systemd-run --user --collect --unit=agent-kakao-listen \
  --property=PartOf=graphical-session.target \
  --property=Restart=on-failure --property=RestartSec=5s \
  --working-directory="$PWD" /usr/bin/python3 -m agent_kakao.cli listen
journalctl --user -u agent-kakao-listen -f -o cat
```

로그 보기만 마치려면 Ctrl+C를 누릅니다. 수신도 중지하려면 `systemctl --user stop agent-kakao-listen`을 실행하세요. 그래픽 세션이 끝나면 서비스도 중지됩니다. 다음 로그인 때 자동으로 시작되지 않습니다.

X11에서 프로세스 확인 간격은 약 1초입니다. 최소화 직후 매우 짧게 나타나는 창은 놓칠 수 있습니다. 창 추적은 최대 4,096개, 창 관리자 프레임 탐색은 4단계로 제한합니다. X 서버 연결이 갑자기 끊기면 감지기도 종료될 수 있습니다.

## 로그인 없는 재현 테스트

```sh
python3 tests/wine_listen_check.py
```

Linux, Wine, Xvfb, xauth, dbus-run-session, Windows embeddable Python이 필요합니다. 테스트 전용 임시 Wine 환경에서 모의 프로그램과 두 개의 감지기를 실행합니다. 실제 카톡 설치나 계정은 필요 없습니다. 메인 창이 최소화된 상태에서 두 소스가 각각 팝업 3개를 감지하는지 확인합니다. 이 테스트로 실제 카톡의 알림 형식까지 검증할 수는 없습니다.
