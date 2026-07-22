# syntax=docker/dockerfile:1.7

FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime AS wheels

WORKDIR /build
COPY backend/requirements.txt /build/requirements.txt
RUN python -m pip wheel --no-cache-dir --wheel-dir /build/wheels -r /build/requirements.txt

FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    FALL_GUARD_HOST=0.0.0.0 \
    FALL_GUARD_PORT=8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl ffmpeg tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 fallguard \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin fallguard \
    && mkdir -p /app/backend /data /models \
    && chown -R fallguard:fallguard /app /data

COPY --from=wheels /build/wheels /tmp/wheels
COPY backend/requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir --no-index --find-links=/tmp/wheels -r /tmp/requirements.txt \
    && rm -rf /tmp/wheels /tmp/requirements.txt

COPY --chown=fallguard:fallguard backend/ /app/backend/

WORKDIR /app/backend
USER fallguard
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD curl --fail --silent --show-error http://127.0.0.1:8000/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "fall_guard_backend.main"]

