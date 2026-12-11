FROM docker.io/library/python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
COPY requirements.txt /tmp/requirements.txt
RUN --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.txt
COPY --chmod=0444 relay.py /opt/camera-relay/relay.py
ENTRYPOINT ["python3", "-I", "-B", "/opt/camera-relay/relay.py"]
