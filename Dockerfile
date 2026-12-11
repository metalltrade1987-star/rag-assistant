# Базовый образ
FROM python:3.11-slim

WORKDIR /app

# Сначала только зависимости — слой кэшируется, пересборка быстрее
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts

# Данные и хранилище — тома (см. docker-compose.yml)
ENV DATA_DIR=/app/data/docs \
    CHROMA_DIR=/app/storage/chroma

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]