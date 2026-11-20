# The live agent worker (services/agent) for LiveKit Cloud's agent hosting. deploy.sh builds the
# context from the repo: the worker, plus the lip-sync rules and phonemes spec its visemes import,
# at the same paths relative to the repo root (/app) as on a laptop.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app/services/agent

# Dependencies first (from uv.lock, as locally), so code changes reuse this layer.
COPY services/agent/pyproject.toml services/agent/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY avatar-assets/scripts/blender/lib /app/avatar-assets/scripts/blender/lib
COPY avatar-assets/specs /app/avatar-assets/specs
COPY services/agent/src ./src
RUN uv sync --frozen --no-dev

# Plugin model files (Silero VAD) in the image, so a woken agent does not fetch them.
RUN .venv/bin/python -m avatar_agent.worker download-files

RUN useradd --system --uid 10001 --no-create-home agent && chown -R agent /app
USER agent

CMD [".venv/bin/python", "-m", "avatar_agent.worker", "start"]
