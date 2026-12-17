#!/bin/sh
set -eu

if [ "$(id -u)" -eq 0 ]; then
    # Docker's short bind syntax can create a fresh, root-owned host directory.
    # Initialize just that empty directory; never chown existing data or files.
    if [ "$(stat -c '%u' /config)" -eq 0 ] && [ -z "$(ls -A /config)" ]; then
        chown 1000:1000 /config
    fi
    exec setpriv --reuid=1000 --regid=1000 --clear-groups \
        --inh-caps=-all --ambient-caps=-all --no-new-privs "$0" "$@"
fi
if [ "$(id -u)" != 1000 ] || [ "$(id -g)" != 1000 ]; then
    echo 'HyperHDR: expected UID/GID 1000:1000' >&2
    exit 1
fi

# Fail loudly rather than starting in read-only mode.
if [ ! -w /config ] ||
   { [ -e /config/db ] && [ ! -w /config/db ]; } ||
   { [ -e /config/db/hyperhdr.db ] && [ ! -w /config/db/hyperhdr.db ]; }; then
    echo 'HyperHDR: /config and its database must be writable by UID/GID 1000:1000' >&2
    exit 1
fi

exec /usr/bin/hyperhdr --service --userdata /config "$@"
