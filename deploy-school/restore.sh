#!/usr/bin/env bash
# คืนค่าฐานข้อมูลจากไฟล์สำรอง:   bash ./restore.sh backups/nextclass-20261130-023000.dump
#   รองรับ .dump (จากการสำรองอัตโนมัติ) และ .json (จาก migrate-from-supabase.sh / db_backup.py)
# ข้อมูลปัจจุบันจะถูกแทนที่ทั้งหมด (สำรองให้อัตโนมัติก่อน 1 ชุด)
set -euo pipefail
cd "$(dirname "$0")"
# เป็น root อยู่แล้ว (เช่น Console ของ Proxmox CT) ก็รันได้เลย ไม่ใช่ root ถึงจะขอสิทธิ์ผ่าน sudo ให้เอง
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then exec sudo bash "./$(basename "$0")" "$@"; fi
  echo "ต้องรันในฐานะ root: พิมพ์  su -  ใส่รหัส root แล้วรัน  bash ./$(basename "$0")  อีกครั้ง"; exit 1
fi
F="${1:-}"
if [ -z "$F" ] || [ ! -f "$F" ]; then
  echo "ใช้:  bash ./restore.sh backups/<ไฟล์>"; echo "ไฟล์ที่มี:"; ls -1t backups | grep -E '\.(dump|json)$' | head -n 10; exit 1
fi
read -r -p "ข้อมูลปัจจุบันจะถูกแทนที่ด้วย $(basename "$F")  พิมพ์ YES เพื่อยืนยัน: " ok
[ "$ok" = "YES" ] || { echo "ยกเลิก"; exit 1; }

docker compose exec -T backup sh /backup-loop.sh now || true
docker compose stop app
case "$F" in
  *.dump)
    docker compose exec -T db sh -c 'pg_restore -U nextclass -d nextclass --clean --if-exists --no-owner --no-privileges' < "$F"
    ;;
  *.json)
    docker compose run --rm --no-deps --user root -v "$(cd "$(dirname "$F")" && pwd):/restore" -w /app/backend \
      app python scripts/db_backup.py restore "/restore/$(basename "$F")" --yes
    ;;
  *) echo "รองรับเฉพาะ .dump หรือ .json"; docker compose start app; exit 1;;
esac
docker compose start app
echo "คืนค่าเสร็จแล้ว"
