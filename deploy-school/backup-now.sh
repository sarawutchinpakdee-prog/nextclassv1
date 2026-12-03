#!/usr/bin/env bash
# สำรองฐานข้อมูลทันที (นอกเหนือจากรอบอัตโนมัติทุกวัน):   bash ./backup-now.sh
set -euo pipefail
cd "$(dirname "$0")"
# เป็น root อยู่แล้ว (เช่น Console ของ Proxmox CT) ก็รันได้เลย ไม่ใช่ root ถึงจะขอสิทธิ์ผ่าน sudo ให้เอง
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then exec sudo bash "./$(basename "$0")" "$@"; fi
  echo "ต้องรันในฐานะ root: พิมพ์  su -  ใส่รหัส root แล้วรัน  bash ./$(basename "$0")  อีกครั้ง"; exit 1
fi
docker compose exec -T backup sh /backup-loop.sh now
ls -lh backups | tail -n 5
