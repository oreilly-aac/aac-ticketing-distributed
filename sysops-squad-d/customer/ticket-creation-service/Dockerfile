# syntax=docker/dockerfile:1
# ticket-creation-service (Customer domain, Python). Build context is this directory:
#   docker build -t local/ticket-creation-service:latest customer/ticket-creation-service
# Everything installs inside the container; the host needs only Docker.

# ---- builder: Python 3.14 (current stable), a venv with the package installed ----------------
FROM python:3.14-slim AS builder
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install .

# ---- runtime: slim image with only the venv --------------------------------------------------
FROM python:3.14-slim
RUN useradd --system --uid 10001 --create-home sysops
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
USER sysops
EXPOSE 8080
CMD ["uvicorn", "ticket_creation_service.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
