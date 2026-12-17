# Debian 13 provides the glibc used by Awawa's official trixie packages.
FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS deb
ARG RELEASE_TAG
ARG DEB_URL
ARG DEB_SHA256
# Extract the trusted payload, without running desktop/host systemd scripts.
RUN set -eu; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl xz-utils; \
    case "$DEB_URL" in \
        "https://github.com/awawa-dev/HyperHDR/releases/download/${RELEASE_TAG}/HyperHDR-"*.deb) ;; \
        *) echo "Unexpected upstream asset URL" >&2; exit 1 ;; \
    esac; \
    curl -fsSL --proto '=https' --proto-redir '=https' --retry 4 --connect-timeout 15 --max-time 180 \
        "$DEB_URL" -o /tmp/hyperhdr.deb; \
    printf '%s  %s\n' "$DEB_SHA256" /tmp/hyperhdr.deb | sha256sum --strict --check; \
    test "$(dpkg-deb -f /tmp/hyperhdr.deb Package)" = hyperhdr; \
    test "$(dpkg-deb -f /tmp/hyperhdr.deb Architecture)" = "$(dpkg --print-architecture)"; \
    dpkg-deb -x /tmp/hyperhdr.deb /opt/deb; \
    mkdir -p /opt/runtime/usr/bin /opt/runtime/usr/lib /opt/runtime/usr/share; \
    mv /opt/deb/usr/bin/hyperhdr /opt/runtime/usr/bin/; \
    mv /opt/deb/usr/lib/hyperhdr /opt/runtime/usr/lib/; \
    mv /opt/deb/usr/share/hyperhdr /opt/runtime/usr/share/

FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
ARG RELEASE_TAG
LABEL org.opencontainers.image.title="HyperHDR for Umbrel" \
      org.opencontainers.image.description="Container packaging of Awawa's official HyperHDR Debian package" \
      org.opencontainers.image.source="https://github.com/mrrioes/mrrioes-Umbrel-AppStore" \
      org.opencontainers.image.url="https://github.com/awawa-dev/HyperHDR" \
      org.opencontainers.image.version="${RELEASE_TAG}" \
      org.opencontainers.image.licenses="MIT"
RUN set -eu; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates libglib2.0-0t64 libsystemd0 libudev1 util-linux xz-utils; \
    rm -rf /var/lib/apt/lists/*; \
    groupadd --gid 1000 hyperhdr; \
    useradd --uid 1000 --gid 1000 --home-dir /config --no-create-home --shell /usr/sbin/nologin hyperhdr; \
    command -v setpriv; \
    install -d -o 1000 -g 1000 -m 0755 /config
COPY --from=deb /opt/runtime/ /
COPY --chmod=0555 entrypoint.sh /usr/local/bin/hyperhdr-entrypoint
ENV HOME=/config
EXPOSE 8090/tcp
ENTRYPOINT ["/usr/local/bin/hyperhdr-entrypoint"]
