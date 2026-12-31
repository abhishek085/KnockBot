FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*   # for the PDFs bots make
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY engine engine
COPY web web
COPY bots bots
COPY harness harness
RUN useradd --uid 1000 knockbot && mkdir /data /shared /home/knockbot && chown knockbot /data /shared /home/knockbot
USER knockbot
ENV KNOCKBOT_DATA=/data KNOCKBOT_SHARED=/shared KNOCKBOT_HOME=/home/knockbot PYTHONUNBUFFERED=1
CMD ["uvicorn", "engine.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
