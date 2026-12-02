FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data \
    SQLITE_DB_PATH=/app/data/researchmate.db \
    CHROMA_PERSIST_DIR=/app/data/chroma_db \
    ENABLE_LOCAL_SBERT=false \
    LOW_MEMORY_MODE=true \
    PORT=10000

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements-cloud.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements-cloud.txt

COPY . .
RUN sed -i 's/\r$//' /app/start.sh \
    && mkdir -p /app/data \
    && chmod +x /app/start.sh

EXPOSE 10000

CMD ["/bin/bash", "/app/start.sh"]
