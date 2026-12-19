FROM docker.io/library/python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
COPY requirements.txt /tmp/requirements.txt
RUN --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.txt
COPY --chmod=0444 relay.py /opt/camera-relay.py
ENTRYPOINT ["python3", "-I", "-B", "/opt/camera-relay.py"]
