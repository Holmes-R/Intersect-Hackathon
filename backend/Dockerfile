FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8000

# Import is idempotent: unchanged CSVs are skipped and user-entered rows in
# SQLite are never reset. Set FORCE_REIMPORT=1 to force a source re-import.
CMD ["sh", "-c", "if [ \"${FORCE_REIMPORT:-0}\" = \"1\" ]; then python -m app.importer --force; else python -m app.importer; fi && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
