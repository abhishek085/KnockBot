FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY engine engine
COPY web web
COPY bots bots
RUN useradd --uid 1000 knockbot && mkdir /data /shared && chown knockbot /data /shared
USER knockbot
ENV KNOCKBOT_DATA=/data KNOCKBOT_SHARED=/shared PYTHONUNBUFFERED=1
CMD ["uvicorn", "engine.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
