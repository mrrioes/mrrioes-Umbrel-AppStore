#!/bin/sh
set -eu
export LC_ALL=C

die() { echo "Caddy: $*" >&2; exit 1; }

if [ -e /etc/caddy/Caddyfile ]; then
    [ -f /etc/caddy/Caddyfile ] && [ -s /etc/caddy/Caddyfile ] ||
        die 'Die eigene Caddyfile muss eine nichtleere Datei sein.'
    exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
fi

if [ -z "${CADDY_DOMAIN:-}" ] && [ -z "${CADDY_BIND_IP:-}" ]; then
    echo 'Caddy: noch nicht konfiguriert. Der Reverse-Proxy öffnet keine Ports.'
    exec sleep 2147483647
fi

valid_name() {
    case "$1" in ''|*[!A-Za-z0-9.-]*) return 1;; esac
    [ "${#1}" -le 253 ] || return 1
    printf '%s\n' "$1" | awk -F. '
        { for (i=1; i<=NF; i++) {
            if (length($i)>63 || $i !~ /^[[:alnum:]]([[:alnum:]-]*[[:alnum:]])?$/) exit 1
          }
        }'
}
valid_port() {
    case "$1" in ''|0*|*[!0-9]*) return 1;; esac
    [ "${#1}" -le 5 ] && [ "$1" -le 65535 ]
}
valid_private_ipv4() {
    case "$1" in ''|*[!0-9.]*) return 1;; esac
    printf '%s\n' "$1" | awk -F. '
        NF != 4 { exit 1 }
        { for (i=1; i<=4; i++) {
            if ($i !~ /^(0|[1-9][0-9]?[0-9]?)$/ || $i+0 > 255) exit 1
          }
          if (!($1==10 || ($1==172 && $2>=16 && $2<=31) || ($1==192 && $2==168))) exit 1
        }'
}

CADDY_HTTPS_PORT=${CADDY_HTTPS_PORT:-8443}
CADDY_UPSTREAM=${CADDY_UPSTREAM:-127.0.0.1:8123}
case "${CADDY_DOMAIN:-}" in
    *.*) valid_name "$CADDY_DOMAIN" || die 'CADDY_DOMAIN: ungültiger DNS-Name.';;
    *) die 'CADDY_DOMAIN: DNS-Name ohne https://, Port oder Pfad eintragen.';;
esac
[ -n "${CADDY_BIND_IP:-}" ] && valid_private_ipv4 "$CADDY_BIND_IP" ||
    die 'CADDY_BIND_IP: private IPv4-Adresse des Umbrel-LAN-Anschlusses eintragen.'
valid_port "$CADDY_HTTPS_PORT" && [ "$CADDY_HTTPS_PORT" -ge 1024 ] ||
    die 'CADDY_HTTPS_PORT: freien Port zwischen 1024 und 65535 eintragen.'
case "$CADDY_UPSTREAM" in *:*) ;; *) die 'CADDY_UPSTREAM: HTTP-Ziel als Host:Port eintragen.';; esac
valid_name "${CADDY_UPSTREAM%:*}" && valid_port "${CADDY_UPSTREAM##*:}" ||
    die 'CADDY_UPSTREAM: HTTP-Ziel als Host:Port eintragen, ohne Schema oder Pfad.'

export CADDY_DOMAIN CADDY_BIND_IP CADDY_HTTPS_PORT CADDY_UPSTREAM
exec caddy run --config /opt/umbrel-caddy/Managed.Caddyfile --adapter caddyfile
