# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WEB_PORT=3000
WORKDIR /app
COPY --chmod=644 requirements.txt ./
RUN --mount=type=secret,id=proxy_ca \
    if [ -f /run/secrets/proxy_ca ]; then \
      PIP_CERT=/run/secrets/proxy_ca pip install --no-cache-dir --disable-pip-version-check -r requirements.txt; \
    else \
      pip install --no-cache-dir --disable-pip-version-check -r requirements.txt; \
    fi
COPY --chmod=644 pilot.py bridge.py mqtt_adapter.py web_ui.py ./
RUN mkdir -p /data && chown 1000:1000 /data
USER 1000:1000
CMD ["python", "bridge.py"]
