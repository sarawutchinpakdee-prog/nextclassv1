#!/usr/bin/env bash
# อัปเดตเป็นโค้ดล่าสุดจาก GitHub แล้ว build ใหม่ (ข้อมูลไม่หาย):   sudo bash ./update.sh
set -euo pipefail
cd "$(dirname "$0")"
docker compose exec -T backup sh /backup-loop.sh now || true
git -C .. pull --ff-only
# ดึง image รุ่นใหม่ของ postgres/caddy/cloudflared (เฉพาะรุ่นย่อย ข้อมูลไม่หาย)
docker compose pull --ignore-buildable --quiet || true
docker compose up -d --build
# Caddyfile อาจเปลี่ยน ให้ Caddy อ่านใหม่
docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || docker compose restart caddy
docker image prune -f >/dev/null
echo "อัปเดตเสร็จแล้ว"
