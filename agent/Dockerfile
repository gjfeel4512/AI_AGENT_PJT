# 재무 Agent 컨테이너. 빌드는 저장소 루트에서: docker build -f agent/Dockerfile -t financeagent-agent .
FROM python:3.12-slim

WORKDIR /app

COPY requirements-agent.txt .
RUN pip install --no-cache-dir -r requirements-agent.txt

COPY agent/ agent/
COPY pipeline/ pipeline/
COPY frontend/ frontend/

ENTRYPOINT ["python", "-m", "agent.cli"]
