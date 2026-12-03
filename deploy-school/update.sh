#!/usr/bin/env bash
# อัปเดตเป็นโค้ดล่าสุดจาก GitHub แล้ว build ใหม่ (ข้อมูลไม่หาย):   bash ./update.sh
set -euo pipefail
cd "$(dirname "$0")"
# เป็น root อยู่แล้ว (เช่น Console ของ Proxmox CT) ก็รันได้เลย ไม่ใช่ root ถึงจะขอสิทธิ์ผ่าน sudo ให้เอง
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then exec sudo bash "./$(basename "$0")" "$@"; fi
  echo "ต้องรันในฐานะ root: พิมพ์  su -  ใส่รหัส root แล้วรัน  bash ./$(basename "$0")  อีกครั้ง"; exit 1
fi
docker compose exec -T backup sh /backup-loop.sh now || true
git -C .. pull --ff-only
# เพิ่มค่าตั้งค่าใหม่จาก .env.example ที่ .env ยังไม่มี (ค่าเดิมไม่ถูกแตะ)
if [ -f .env ]; then
  grep -E '^[A-Z_]+=' .env.example | while IFS= read -r line; do
    grep -q "^${line%%=*}=" .env || { echo "$line" >> .env; echo "เพิ่มค่าใหม่ใน .env: ${line%%=*}"; }
  done
fi
# ดึง image รุ่นใหม่ของ postgres/caddy/cloudflared (เฉพาะรุ่นย่อย ข้อมูลไม่หาย)
docker compose pull --ignore-buildable --quiet || true
docker compose up -d --build
# Caddyfile อาจเปลี่ยน ให้ Caddy อ่านใหม่
docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || docker compose restart caddy
docker image prune -f >/dev/null
echo "อัปเดตเสร็จแล้ว"
