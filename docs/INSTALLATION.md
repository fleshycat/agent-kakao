# 설치와 업데이트

[English](INSTALLATION.en.md) · [빠른 시작](../README.md#빠른-시작) · [전체 명령어](COMMANDS.md)

카카오톡에 먼저 로그인하세요. Python 패키지로 설치할 때는 Python 3.11 이상이 필요합니다. 윈도우 10·11에서는 PC 카카오톡, macOS에서는 Mac App Store의 카카오톡(26.10.0으로 시험)을 씁니다. 표준 라이브러리만 씁니다. 윈도우에서 단일 실행 파일(`agent-kakao.exe`)을 쓰면 Python이 없어도 됩니다.

카카오톡 화면은 한국어로 설정합니다. 설치 방법은 하나만 선택하세요. [Windows](#windows) · [macOS](#macos) · [Python](#python) · [초기 설정](#초기-설정)

## Windows

1.2.0부터 릴리스마다 Python이 필요 없는 단일 실행 파일 `agent-kakao.exe`(64비트)와 그 SHA-256(`agent-kakao.exe.sha256`)이 [Releases](https://github.com/seunggabi/agent-kakao/releases)에 올라갑니다. 1.1.0까지의 릴리스에는 없습니다.

[Scoop](https://scoop.sh)으로 설치합니다. 업데이트는 `scoop update agent-kakao`로 합니다.

```powershell
scoop bucket add seunggabi https://github.com/seunggabi/scoop-bucket
scoop install agent-kakao
```

### 단일 실행 파일과 체크섬

exe를 직접 받아도 됩니다. 실행하기 전에 체크섬을 확인합니다. 두 값이 다르면 실행하지 말고 지웁니다.

```powershell
$base = "https://github.com/seunggabi/agent-kakao/releases/latest/download"
Invoke-WebRequest "$base/agent-kakao.exe" -OutFile agent-kakao.exe
Invoke-WebRequest "$base/agent-kakao.exe.sha256" -OutFile agent-kakao.exe.sha256
(Get-FileHash agent-kakao.exe -Algorithm SHA256).Hash.ToLower()   # 아래 줄의 첫 값과 같아야 합니다
Get-Content agent-kakao.exe.sha256
```

받은 파일은 PATH에 있는 폴더로 옮깁니다. 코드 서명이 없어 처음 실행할 때 SmartScreen 경고가 뜰 수 있습니다(추가 정보, 실행). exe에서는 `self-update`가 `managed_by_binary`를 돌려줍니다. Scoop, 한 줄 설치 다시 실행, 새 exe 받기 중 하나로 업데이트합니다.

### PowerShell 설치 스크립트

PowerShell 한 줄 설치도 됩니다. Python 3.11 이상이 있으면 pipx가 있을 때는 pipx로, 없으면 pip로 설치하고, Python `Scripts` 폴더를 사용자 PATH에 넣은 뒤 `doctor`를 실행합니다. Python이 없으면 대신 `agent-kakao.exe`를 받을지 묻고, 받은 파일의 SHA-256이 릴리스에 올린 값과 같을 때만 `%LOCALAPPDATA%\Programs\agent-kakao`에 설치합니다. Python이 있어도 exe를 쓰려면, 또는 묻지 않고 받으려면 먼저 `$env:AGENT_KAKAO_EXE = "1"`을 실행합니다. 물어볼 수 없는 환경에서는 받지 않고, 빈 대답도 '아니요'로 봅니다. exe로 설치한 뒤 다시 실행하면 새 exe로 업데이트합니다. exe에서 pip 설치로 돌아가려면 Python 3.11 이상을 설치하고 `%LOCALAPPDATA%\Programs\agent-kakao` 폴더를 지운 뒤 다시 실행합니다.

```powershell
irm https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.ps1 | iex
```

`agent-kakao`를 찾을 수 없다고 나오면 Python `Scripts` 폴더가 PATH에 없는 것입니다. 한 줄 설치를 썼다면 새 터미널을 엽니다. 직접 설치했다면 아래 명령이 알려주는 폴더를 PATH에 넣습니다.

```powershell
python -c "import sysconfig; print(sysconfig.get_path('scripts'))"
```

## macOS

Homebrew로 설치합니다. Python도 Homebrew가 맞춰 줍니다.

```bash
brew install seunggabi/tap/agent-kakao
```

[install.sh](../install.sh)를 내려받아 내용을 읽어 본 뒤 실행해도 됩니다. Homebrew가 있으면 Homebrew로, 없으면 pipx로, pipx도 없으면 `pip install --user`로 설치하고 `doctor`를 실행합니다. [Python](#python)의 `pip`나 `pipx` 명령으로 직접 설치해도 됩니다.

```bash
curl -fsSLO https://raw.githubusercontent.com/seunggabi/agent-kakao/v1.7.0/install.sh
sh install.sh
```

명령을 실행하는 앱(터미널, iTerm, 또는 Claude Code·Claude Desktop 같은 MCP 클라이언트)에 손쉬운 사용(Accessibility) 권한이 필요합니다. 시스템 설정, 개인정보 보호 및 보안, 손쉬운 사용에서 그 앱을 켜고 앱을 다시 시작합니다. 그다음 확인합니다.

```bash
agent-kakao doctor        # 권한을 주기 전에는 accessibility 점검이 실패합니다
```

`pip install --user`로 설치하면 `~/Library/Python/3.x/bin`이 PATH에 없을 수 있습니다. pipx는 이 문제가 없습니다.

## Python

[PyPI](https://pypi.org/project/agent-kakao/)에도 릴리스마다 올라갑니다. pipx로 설치하거나, 설치 없이 uvx로 MCP 서버를 띄웁니다.

```powershell
pipx install agent-kakao
```

설치하지 않고 실행하려면 `uvx`로 `init`과 방 등록을 먼저 진행합니다. 예를 들어 `uvx agent-kakao init`처럼 [빠른 시작](../README.md#빠른-시작)의 각 명령 앞에 `uvx`를 붙이세요. `mcp`는 클라이언트가 실행하는 표준입출력 서버입니다.

```powershell
uvx agent-kakao mcp --tools read
```

pip나 pipx로 GitHub 릴리스를 직접 설치해도 됩니다. 아래 명령은 모두 릴리스 태그(main이 아닌)를 설치합니다.

```powershell
pip install "agent-kakao @ https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz"
```

```powershell
pipx install https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz
```

설치 없이 MCP 서버만 띄울 때는 uvx를 씁니다.

```powershell
uvx --from https://github.com/seunggabi/agent-kakao/archive/refs/tags/v1.7.0.tar.gz agent-kakao mcp --tools read
```

## 초기 설정

**읽기 전용으로 시작하려면** [빠른 시작의 권장 답변](../README.md#빠른-시작)을 확인한 뒤 `init`을 실행하세요. 이미 켜진 `read_any`까지 끄려면 `agent-kakao allow-any --off`를 실행합니다.

설치한 뒤 첫 설정을 합니다. 약관 위험에 동의하는지, 나와의 채팅 제목, 전송 허용 여부, 받은 파일 목록 허용 여부, `send` 설정이 없는 방도 보낼 수 있게 할지(`defaults.send`), 허용 목록 밖의 아무 방이든 정확한 제목으로 읽고 보낼지(`allow-any --send`), 안전 모드를 차례로 묻습니다. Enter는 전송·받은 파일·`send` 설정이 없는 방·아무 방 질문에서 "예", 안전 모드에서 "아니요"이고, 설정에 이미 적힌 값이 있으면 그 값을 따릅니다. 아무 방을 열어 두고 싶지 않으면 그 질문에 `n`이라고 답하거나 나중에 `agent-kakao allow-any --off`를 실행합니다.

끝에서 터미널이고 `gh`가 있으며 아직 별을 누르지 않았다면, `init`은 `gh`로 이 저장소에 별을 누를지 딱 한 번 묻습니다. 기본값은 "아니요"이고 `y`라고 답할 때만 별을 누릅니다. 이미 별을 눌렀으면 아무것도 묻지 않고, `gh`가 없거나 로그인이 안 되어 있으면 묻는 대신 저장소 링크를 한 번 보여 줍니다. 이 질문을 끄려면 `AGENT_KAKAO_NO_STAR=1`을 설정합니다.

```powershell
agent-kakao init
```

`doctor`는 윈도우·Python 버전, 설정 스위치, 카톡 실행 여부, 시험한 카톡 버전인지, 카톡 실행 파일 서명, 클립보드 기록, 확인 안 된 전송 수를 점검합니다. 방 제목과 경로는 빼고 출력하므로 문제 신고에 쓸 수 있습니다. `data.ok`와 개별 점검 결과를 확인하세요.

```powershell
agent-kakao doctor
```

## 업데이트

Scoop은 `scoop update agent-kakao`, Homebrew는 `brew upgrade agent-kakao`, pipx는 `pipx upgrade agent-kakao`를 사용하세요. 단일 실행 파일은 새 버전을 내려받아 교체합니다. pip로 설치한 경우 다음 명령으로 최신 정식 릴리스를 설치합니다.

```powershell
agent-kakao self-update
```
