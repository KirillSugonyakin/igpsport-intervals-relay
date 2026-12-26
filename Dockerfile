FROM python:3.13-slim

ARG INTERVALSSYNC_REPOSITORY=https://github.com/KirillSugonyakin/intervalssync.git
ARG INTERVALSSYNC_REF=6c2b84e1cb5c705121f0063ccebb80e00122b8e3

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FIT_DOWNLOAD_DIR=/data/fits

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --upgrade pip \
    && python -m pip install "intervalssync[coros-password] @ git+${INTERVALSSYNC_REPOSITORY}@${INTERVALSSYNC_REF}"

WORKDIR /app
COPY scripts/relay_observations.py /app/scripts/relay_observations.py
COPY scripts/relay_health.py /app/scripts/relay_health.py
COPY scripts/relay_output.py /app/scripts/relay_output.py
COPY scripts/coros_netdata.py /app/scripts/coros_netdata.py
COPY scripts/relay_state.py /app/scripts/relay_state.py
COPY scripts/sync-loop.sh /app/scripts/sync-loop.sh
COPY scripts/record-sync-state.py /app/scripts/record-sync-state.py
COPY scripts/collect-workout-lifecycle-inputs.py /app/scripts/collect-workout-lifecycle-inputs.py
COPY scripts/snapshot-workout-events.py /app/scripts/snapshot-workout-events.py
COPY scripts/reconcile-workout-state.py /app/scripts/reconcile-workout-state.py
RUN chmod +x /app/scripts/sync-loop.sh \
    && mkdir -p /data/fits

ENTRYPOINT ["/app/scripts/sync-loop.sh"]
