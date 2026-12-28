FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000 NEXUS_DATA_DIR=/data
RUN apt-get update && apt-get install -y --no-install-recommends git nodejs ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN groupadd -g 10001 nexus && useradd -u 10001 -g nexus -d /home/nexus -m nexus && mkdir -p /data && chown nexus:nexus /data
COPY --chown=nexus:nexus nexus ./nexus
COPY --chown=nexus:nexus web ./web
COPY --chown=nexus:nexus server.py .
USER nexus
EXPOSE 8000
CMD ["sh","-c","exec uvicorn server:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-proxy-headers --limit-concurrency 80 --timeout-keep-alive 10"]
