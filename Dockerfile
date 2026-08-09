# Build:
#   docker build -t pipecat-server .
#
# Migrations are NOT run automatically on container start. Run them
# explicitly:
#   docker run --rm --env-file .env pipecat-server alembic upgrade head
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

# Install deps first so they cache across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App source.
COPY . .

EXPOSE 8765

CMD ["uvicorn", "servers.twilio_server:app", "--host", "0.0.0.0", "--port", "8765"]
