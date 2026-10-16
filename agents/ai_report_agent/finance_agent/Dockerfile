FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-service.txt -r requirements-live.txt
COPY . .
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.service:app", "--host", "0.0.0.0", "--port", "8000"]
