# Lets MCP directories (Glama and others) start the server and list its tools. The tools that drive
# KakaoTalk need the Windows or macOS desktop app, so inside this container they report that it is missing.
FROM python:3.12-slim
WORKDIR /src
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES ./
COPY agent_kakao ./agent_kakao
RUN pip install --no-cache-dir . && rm -rf /src
ENTRYPOINT ["agent-kakao", "mcp"]
