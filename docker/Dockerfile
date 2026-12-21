# IrisRF container image (linux/amd64 and linux/arm64, e.g. a Raspberry Pi 4/5 running ASL3).
#   docker build -f docker/Dockerfile -t irisrf .
#   docker build -f docker/Dockerfile --build-arg EXTRAS=wake,realtime,whisper -t irisrf:whisper .
FROM python:3.13-slim

ARG EXTRAS=wake,realtime,access,passkey,users,sats
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    IRISRF_CONFIG=/config/config.toml

WORKDIR /opt/irisrf
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY irisrf ./irisrf

# openwakeword is installed with --no-deps: its declared dependencies include training-only packages
# (scikit-learn, scipy, tflite) that IrisRF never uses; irisrf/wake.py serves empty modules for the
# sklearn/scipy imports instead. No wake-word or feature models are put in the image (see docs/LICENSE-AUDIT.md):
# the feature models are fetched on first start, and you mount your own wake model.
RUN pip install ".[${EXTRAS}]" \
 && pip install --no-deps "openwakeword==0.6.0" \
 && rm -rf /root/.cache \
 && groupadd --system --gid 1000 irisrf \
 && useradd --system --uid 1000 --gid 1000 --create-home --home-dir /home/irisrf irisrf \
 && mkdir -p /data /config \
 && chown irisrf:irisrf /data

USER irisrf
VOLUME ["/data"]
EXPOSE 8090
ENTRYPOINT ["irisrf"]
CMD ["run"]
