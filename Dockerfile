# syntax=docker/dockerfile:1
#
# Core asset QC pipeline (glTF + OpenUSD). No DCC applications, no GUI packages.
#
#   docker build -t asset-qc .
#   docker run --rm -v "$PWD/tests/fixtures/assets:/work/assets:ro" asset-qc validate assets/valid
#
# Build without OpenUSD or the web app (smaller image):  docker build --build-arg EXTRAS= -t asset-qc .
# A Blender image is a separate concern: see README "Docker".

ARG PYTHON_VERSION=3.11

# ---- build stage: produce wheels for the project and its runtime extras
FROM python:${PYTHON_VERSION}-slim AS build
ARG EXTRAS=usd,app
WORKDIR /src
COPY pyproject.toml README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/pip \
    if [ -n "$EXTRAS" ]; then target=".[${EXTRAS}]"; else target="."; fi \
    && pip wheel --wheel-dir /wheels "$target"

# ---- runtime stage
FROM python:${PYTHON_VERSION}-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin qc

COPY --from=build /wheels /tmp/wheels
RUN pip install --no-index --find-links=/tmp/wheels /tmp/wheels/*.whl \
    && rm -rf /tmp/wheels \
    && asset-qc list-rules

USER qc
WORKDIR /work
# The QC review tickets app: docker run -p 8000:8000 -v "$PWD:/work" asset-qc serve --host 0.0.0.0 --assets assets
EXPOSE 8000
ENTRYPOINT ["asset-qc"]
CMD ["--help"]
