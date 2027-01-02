FROM postgres:17-alpine AS database
COPY --chmod=0555 docker/init-db.sh /docker-entrypoint-initdb.d/10-asexec.sh

FROM python:3.13-slim AS base
WORKDIR /opt/asexec
ENV PATH="/opt/asexec/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/asexec
RUN pip install --no-cache-dir uv==0.12.23 && useradd -m -u 1000 asexec
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --extra team --no-install-project
COPY src src
RUN uv sync --locked --no-dev --extra team --no-editable
USER asexec
CMD ["python","-m","examples.dashboard.container"]

FROM base AS codex
USER root
COPY docker/codex.py /tmp/
RUN python /tmp/codex.py && codex --version && bwrap --version
USER asexec
COPY --chown=asexec:asexec examples examples

FROM base AS offline
COPY --chown=asexec:asexec examples examples
