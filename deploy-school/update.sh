#!/usr/bin/env bash
# อัปเดตเป็นโค้ดล่าสุดจาก GitHub แล้ว build ใหม่ (ข้อมูลไม่หาย):   sudo bash ./update.sh
set -euo pipefail
cd "$(dirname "$0")"
docker compose exec -T backup sh /backup-loop.sh now || true
git -C .. pull --ff-only
docker compose up -d --build
docker image prune -f >/dev/null
echo "อัปเดตเสร็จแล้ว"
