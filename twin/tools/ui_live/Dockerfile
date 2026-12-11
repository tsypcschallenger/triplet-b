# The HTML Twin UI and its proxy (serve.py, standard library only). Build context: the repo root.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/twin
COPY twin/tools/ui_live/serve.py tools/ui_live/serve.py
COPY twin/docs/ui-reference docs/ui-reference
RUN useradd --system --uid 10001 ui
USER ui
EXPOSE 8090
# the layers' addresses and keys come from the environment (docker-compose.yml); no key reaches the browser
CMD ["python", "tools/ui_live/serve.py", "--port", "8090", "--host", "0.0.0.0"]
