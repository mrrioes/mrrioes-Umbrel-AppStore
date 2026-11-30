#!/bin/sh
set -eu
umask 077
if [ ! -e /run/tessera/ha_token ]; then
  (set -C; printf '%s\n' 'setup-required' > /run/tessera/ha_token) 2>/dev/null || [ -e /run/tessera/ha_token ]
fi
exec python3 /app/server.py
