#!/usr/bin/env bash
# HIMS encrypted backup (Linux / Docker host). Run daily from cron.
# Dumps PostgreSQL + the encrypted file store, then encrypts the archive with
# a passphrase (AES-256, gpg). Keep copies OFF this server.
#   HIMS_BACKUP_PASSPHRASE=... ./scripts/backup.sh
set -euo pipefail
cd "$(dirname "$0")/.."
: "${HIMS_BACKUP_PASSPHRASE:?Set HIMS_BACKUP_PASSPHRASE}"
OUT=backups
mkdir -p "$OUT"
STAMP=$(date +%Y%m%d-%H%M%S)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

docker compose exec -T db pg_dump -U hims --format=custom hims > "$WORK/hims.dump"
docker compose cp api:/app/storage "$WORK/storage"
tar -C "$WORK" -czf - . | gpg --batch --yes --symmetric --cipher-algo AES256 \
    --passphrase-fd 3 3<<<"$HIMS_BACKUP_PASSPHRASE" -o "$OUT/hims-backup-$STAMP.tar.gz.gpg"
echo "Backup written: $OUT/hims-backup-$STAMP.tar.gz.gpg"
find "$OUT" -name 'hims-backup-*.gpg' -mtime +30 -delete
