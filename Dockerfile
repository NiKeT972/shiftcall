# ShiftCall: one container with the API and the built web UI.
# Hugging Face Spaces (Docker SDK) expects port 7860 and a non-root user with uid 1000;
# Render and other hosts set $PORT, which is honoured too.

FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    ENABLE_SCHEDULER=false CALL_MODE=text MAIL_MODE=local TWILIO_ENABLED=false STORE_AUDIO=false PORT=7860
RUN useradd -m -u 1000 app
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY --chown=app:app backend/ backend/
COPY --chown=app:app config/ config/
COPY --from=ui --chown=app:app /ui/dist frontend/dist
RUN mkdir -p backend/var && chown -R app:app backend/var
USER app
WORKDIR /app/backend
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"7860\")}/api/health')"
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers --forwarded-allow-ips '*'"]
