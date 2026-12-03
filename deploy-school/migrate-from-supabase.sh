#!/usr/bin/env bash
# ย้ายข้อมูลทั้งหมดจาก Supabase (เว็บเดิมบน Render) มาเครื่องโรงเรียน:   bash ./migrate-from-supabase.sh
# ข้อมูลในเครื่องนี้จะถูกแทนที่ทั้งหมด (รวมบัญชีผู้ใช้ — ใช้ชื่อ/รหัสผ่านเดิมจากเว็บเก่าเข้าได้เลย)
#
# วิธีหลัก: ใช้สคริปต์ของระบบเอง (backend/scripts/db_backup.py) ดึงทุกตารางเป็นไฟล์ JSON แล้วนำเข้า
# ไม่ขึ้นกับเวอร์ชัน PostgreSQL และตรวจนับแถวให้อัตโนมัติ
set -euo pipefail
cd "$(dirname "$0")"
# เป็น root อยู่แล้ว (เช่น Console ของ Proxmox CT) ก็รันได้เลย ไม่ใช่ root ถึงจะขอสิทธิ์ผ่าน sudo ให้เอง
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then exec sudo bash "./$(basename "$0")" "$@"; fi
  echo "ต้องรันในฐานะ root: พิมพ์  su -  ใส่รหัส root แล้วรัน  bash ./$(basename "$0")  อีกครั้ง"; exit 1
fi
[ -f .env ] || { echo "ยังไม่ได้ติดตั้ง — รัน bash ./install.sh ก่อน"; exit 1; }
mkdir -p backups

SRC="${SUPABASE_DB_URL:-}"
if [ -z "$SRC" ]; then
  echo "วาง Connection string ของ Supabase (Project -> Connect -> Session pooler, พอร์ต 5432)"
  echo "รูปแบบ: postgresql://postgres.xxxx:รหัสผ่าน@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
  read -r -s -p "Connection string (ไม่แสดงตอนพิมพ์): " SRC; echo
fi
case "$SRC" in postgres://*|postgresql://*) ;; *) echo "ต้องขึ้นต้นด้วย postgresql://"; exit 1;; esac

STAMP=$(date +%Y%m%d-%H%M%S)
OUT="supabase-$STAMP.json"
RUN=(docker compose run --rm --no-deps --user root -v "$(pwd)/backups:/backups" -w /app/backend)

echo "== 1/4 สำรองข้อมูลปัจจุบันของเครื่องนี้ไว้ก่อน =="
docker compose exec -T backup sh /backup-loop.sh now || true

echo "== 2/4 ดึงข้อมูลจาก Supabase -> backups/$OUT =="
"${RUN[@]}" -e DATABASE_URL="$SRC" app python scripts/db_backup.py backup --out "/backups/$OUT"

echo "== 3/4 หยุดเว็บชั่วคราว แล้วนำเข้าข้อมูล =="
docker compose stop app
"${RUN[@]}" app python scripts/db_backup.py restore "/backups/$OUT" --yes

echo "== 4/4 เปิดเว็บอีกครั้ง =="
docker compose start app
echo "เสร็จแล้ว — เข้าเว็บด้วยชื่อผู้ใช้/รหัสผ่านเดิมจากเว็บเก่า  (ไฟล์ข้อมูลที่ดึงมา: backups/$OUT)"
