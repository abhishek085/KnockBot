FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*   # for the PDFs bots make
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
RUN mkdir words
# Word vectors (potion-base-8M, MIT license), to find memories by meaning without any model server
ADD --chmod=644 --checksum=sha256:1394523a67ddd404a825428018c0582a6998bcfa044ecbcbf1f4d71adb94c61c https://huggingface.co/minishlab/potion-base-8M/resolve/bf8b056651a2c21b8d2565580b8569da283cab23/vocab.txt words/
ADD --chmod=644 --checksum=sha256:f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2 https://huggingface.co/minishlab/potion-base-8M/resolve/bf8b056651a2c21b8d2565580b8569da283cab23/model.safetensors words/
COPY engine engine
COPY web web
COPY bots bots
COPY harness harness
RUN useradd --uid 1000 knockbot && mkdir /data /shared /home/knockbot && chown knockbot /data /shared /home/knockbot
USER knockbot
ENV KNOCKBOT_DATA=/data KNOCKBOT_SHARED=/shared KNOCKBOT_HOME=/home/knockbot PYTHONUNBUFFERED=1
CMD ["uvicorn", "engine.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
