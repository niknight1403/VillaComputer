#!/bin/sh
set -eu
if [ -n "${RAILWAY_ENVIRONMENT_ID:-}" ] && [ "${RAILWAY_VOLUME_MOUNT_PATH:-}" != /data ]; then
    echo "Missing persistent /data volume" >&2
    exit 1
fi
install -d -o www-data -g www-data -m 0700 /data/villa
rm -f /etc/apache2/mods-enabled/mpm_event.* /etc/apache2/mods-enabled/mpm_worker.*
apache2ctl configtest
exec apache2-foreground
