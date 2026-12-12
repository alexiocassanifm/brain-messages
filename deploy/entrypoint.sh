#!/bin/sh
set -eu
umask 077
if [ "$(id -u)" = 0 ]; then
  # Railway volumes can arrive owned by root. Only prepare this service's subdirectory.
  install -d -m 0700 -o 10002 -g 10002 /data/brain-messages
  exec gosu 10002:10002 sh /app/deploy/entrypoint.sh "$@"
fi
if [ "$1" = host ]; then
  if [ -n "${RAILWAY_PROJECT_ID:-}" ] && [ "${RAILWAY_VOLUME_MOUNT_PATH:-}" != /data ]; then
    echo "Attach a persistent volume at /data before serving on Railway." >&2
    exit 1
  fi
  exec /app/brain-messages serve --bootstrap --bind 0.0.0.0
fi
exec /app/brain-messages "$@"
