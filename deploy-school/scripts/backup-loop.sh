#!/bin/sh
# รันอยู่ในคอนเทนเนอร์ "backup": สำรองฐานข้อมูลทุกวันตามเวลา BACKUP_TIME แล้วลบไฟล์ที่เก่ากว่า BACKUP_KEEP_DAYS วัน
# ไฟล์อยู่ที่ deploy-school/backups/nextclass-YYYYmmdd-HHMMSS.dump (คืนค่าด้วย ./restore.sh)
set -u
TIME="${BACKUP_TIME:-02:30}"
KEEP="${BACKUP_KEEP_DAYS:-14}"
mkdir -p /backups

backup_once() {
  f="/backups/nextclass-$(date +%Y%m%d-%H%M%S).dump"
  if pg_dump -Fc --no-owner --no-privileges -f "$f.part"; then
    mv "$f.part" "$f"
    echo "$(date '+%F %T') สำรองสำเร็จ: $(basename "$f") ($(du -h "$f" | cut -f1))"
    find /backups -maxdepth 1 -name 'nextclass-*.dump' -mtime +"$KEEP" -print -delete
  else
    rm -f "$f.part"
    echo "$(date '+%F %T') สำรองไม่สำเร็จ (ดู error ด้านบน)" >&2
  fi
}

if [ "${1:-}" = "now" ]; then backup_once; exit 0; fi

echo "บริการสำรองข้อมูลเริ่มแล้ว: ทุกวันเวลา $TIME น. เก็บ $KEEP วัน"
while true; do
  now=$(date +%s)
  target=$(date -d "$(date +%F) $TIME" +%s 2>/dev/null || date -D '%Y-%m-%d %H:%M' -d "$(date +%F) $TIME" +%s)
  [ "$target" -le "$now" ] && target=$((target + 86400))
  sleep $((target - now))
  backup_once
done
