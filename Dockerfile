FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POCKETSIGNALG_HOST=0.0.0.0 \
    POCKETSIGNALG_PORT=8765 \
    POCKETSIGNALG_DB=/data/pocketsignalg.sqlite3 \
    POCKETSIGNALG_VAULT_FILE=/data/.vault.enc \
    POCKETSIGNALG_VAULT_KEY_FILE=/data/.vault-key

COPY requirements.txt .
RUN pip install --no-cache-dir cryptography

COPY *.py index.html styles.css app.js manifest.json ./

RUN mkdir -p /data && useradd -m trader && chown -R trader:trader /app /data
USER trader

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=4)"

CMD ["python", "server.py"]
