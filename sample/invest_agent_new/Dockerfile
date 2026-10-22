# Supervisor 컨테이너. 빌드는 저장소 루트에서:
#   docker build -f sample/invest_agent_new/Dockerfile -t financeagent-supervisor .
FROM python:3.12-slim

WORKDIR /app

COPY sample/invest_agent_new/requirements.txt sample/invest_agent_new/requirements.txt
RUN pip install --no-cache-dir -r sample/invest_agent_new/requirements.txt

COPY sample/invest_agent_new/ sample/invest_agent_new/
COPY frontend/ frontend/

WORKDIR /app/sample/invest_agent_new
ENTRYPOINT ["python", "-m", "uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8020"]
