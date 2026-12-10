FROM python:3.12-slim-bookworm AS dependencies

WORKDIR /app

RUN python -m pip install --no-cache-dir poetry==2.5.1 \
    && python -m venv /opt/venv

ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY pyproject.toml poetry.lock ./
RUN poetry sync --only main --no-root --no-interaction

FROM python:3.12-slim-bookworm

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN groupadd --gid 10001 dashboard \
    && useradd --uid 10001 --gid dashboard --create-home dashboard

COPY --from=dependencies /opt/venv /opt/venv
COPY src/ ./src/
COPY data/ ./data/
COPY ml_models/ ./ml_models/

USER 10001:10001
EXPOSE 5000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:5000/', timeout=3).close()"]

CMD ["python", "-m", "soc_dashboard", "--host", "0.0.0.0", "--no-run-browser"]
