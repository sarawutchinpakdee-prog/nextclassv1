#!/usr/bin/env bash
# สำรองฐานข้อมูลทันที (นอกเหนือจากรอบอัตโนมัติทุกวัน):   sudo bash ./backup-now.sh
set -euo pipefail
cd "$(dirname "$0")"
docker compose exec -T backup sh /backup-loop.sh now
ls -lh backups | tail -n 5
