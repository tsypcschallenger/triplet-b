# The Guardian service (NexaGuard). Build context: guardian/
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.28 /uv /uvx /bin/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_NO_DEV=1
WORKDIR /app
COPY pyproject.toml uv.lock* ./
# --frozen with a committed uv.lock (reproducible); resolves from pyproject.toml if the lock is missing
RUN if [ -f uv.lock ]; then uv sync --frozen --no-install-project; else uv sync --no-install-project; fi
COPY src/guardian ./src/guardian
RUN if [ -f uv.lock ]; then uv sync --locked --no-editable; else uv sync --no-editable; fi
COPY config ./config
COPY mocks ./mocks
COPY tools ./tools
COPY scenarios ./scenarios
# the state volume must be writable for whatever uid compose runs us as (user: "${UID}:${GID}")
RUN mkdir -p /data /logs && chmod 777 /data /logs
ENV PATH="/app/.venv/bin:$PATH" GUARDIAN_CONFIG_DIR=/app/config GUARDIAN_STATE_DIR=/data
# 8003: the Guardian's port in the triplet (root docker-compose.yml, GUARDIAN_URL=http://guardian:8003)
EXPOSE 8003
CMD ["uvicorn", "guardian.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8003"]
