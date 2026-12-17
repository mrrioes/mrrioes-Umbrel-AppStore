#!/bin/sh
set -eu

if [ "$(id -u)" -eq 0 ]; then
    # Docker may create the bind directory as root. The previous image may
    # also leave a root-owned SQLite path. Validate first, then hand over only
    # this known set of paths, without following links or changing modes.
    check_path() {
        path=$1
        kind=$2
        if [ -L "$path" ]; then
            echo "HyperHDR: refusing symlink $path" >&2
            exit 1
        fi
        if [ "$kind" = directory ]; then
            [ -d "$path" ] || { [ "$path" != /config ] && [ ! -e "$path" ]; }
        else
            [ ! -e "$path" ] || { [ -f "$path" ] && [ "$(stat -c '%h' "$path")" = 1 ]; }
        fi || { echo "HyperHDR: unexpected type or link count for $path" >&2; exit 1; }
    }
    check_path /config directory
    check_path /config/db directory
    for suffix in '' -wal -shm -journal; do
        check_path "/config/db/hyperhdr.db$suffix" file
    done
    hand_over() {
        if [ -e "$1" ] && [ "$(stat -c '%u' "$1")" = 0 ]; then
            chown -h 1000:1000 -- "$1"
        fi
    }
    # Keep parent directories traversable until their contained files are done.
    for suffix in '' -wal -shm -journal; do
        hand_over "/config/db/hyperhdr.db$suffix"
    done
    hand_over /config/db
    hand_over /config
    exec setpriv --reuid=1000 --regid=1000 --clear-groups \
        --inh-caps=-all --ambient-caps=-all --no-new-privs "$0" "$@"
fi
if [ "$(id -u)" != 1000 ] || [ "$(id -g)" != 1000 ]; then
    echo 'HyperHDR: expected UID/GID 1000:1000' >&2
    exit 1
fi

# Fail loudly rather than starting in read-only mode.
for path in /config /config/db /config/db/hyperhdr.db \
    /config/db/hyperhdr.db-wal /config/db/hyperhdr.db-shm /config/db/hyperhdr.db-journal; do
    if { [ "$path" = /config ] || [ -e "$path" ]; } && [ ! -w "$path" ]; then
        echo "HyperHDR: $path must be writable by UID/GID 1000:1000" >&2
        exit 1
    fi
done

exec /usr/bin/hyperhdr --service --userdata /config "$@"
