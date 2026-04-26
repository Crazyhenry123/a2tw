# =============================================================================
# Agent2TheWorld — Multi-stage Dockerfile for all backend services
# Build with: docker build --build-arg SERVICE_NAME=identity -t a2tw-identity .
# =============================================================================

# ---- Stage 1: base — shared packages + common dependencies ----
FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm AS base

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

# Install shared packages (changes less often → cached layer)
COPY packages/a2tw_dal/ /packages/a2tw_dal/
COPY packages/a2tw_common/ /packages/a2tw_common/
# a2tw_runtime is the generated-agent SDK; the deployment service
# imports its frontmatter parser in CodeValidator. Installing here
# keeps the validator's SKILL.md check authoritative across services.
COPY packages/a2tw_runtime/ /packages/a2tw_runtime/
RUN pip install --no-cache-dir /packages/a2tw_dal/ /packages/a2tw_common/ /packages/a2tw_runtime/

# ---- Stage 2: service — copy and install a specific service ----
FROM base AS service

ARG SERVICE_NAME
RUN test -n "$SERVICE_NAME" || (echo "SERVICE_NAME build arg is required" && exit 1)

COPY services/${SERVICE_NAME}/ /app/
WORKDIR /app
# Install service deps from pyproject.toml without building the package itself
RUN pip install --no-cache-dir $(python -c "import tomllib,pathlib;d=tomllib.loads(pathlib.Path('pyproject.toml').read_text());print(' '.join(d['project']['dependencies']))")
# Deployment service needs latest boto3 for AgentCore codeConfiguration API
RUN if [ "$SERVICE_NAME" = "deployment" ]; then pip install --no-cache-dir --upgrade boto3 botocore; fi
ENV PYTHONPATH=/app

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${A2TW_SERVICE_PORT:-8000}"]

# ---- Stage 3: dev — adds test and lint tooling ----
FROM service AS dev

RUN pip install --no-cache-dir pytest pytest-asyncio ruff httpx
