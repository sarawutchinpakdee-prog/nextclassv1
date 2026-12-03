#!/usr/bin/env bash
# ติดตั้ง Next Class บน Ubuntu Server (รันครั้งแรกครั้งเดียว):   sudo bash ./install.sh
# - ลง Docker ถ้ายังไม่มี
# - สร้าง .env พร้อมรหัสผ่านฐานข้อมูล / JWT_SECRET / รหัส Admin แบบสุ่ม
# - build และเปิดระบบ แล้วพิมพ์ที่อยู่เว็บ + รหัส Admin ให้
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(id -u)" -ne 0 ]; then echo "กรุณารันด้วย sudo:  sudo bash ./install.sh"; exit 1; fi

# Proxmox CT (LXC) ต้องเปิด Nesting (และ keyctl ถ้าเป็น Unprivileged) ไม่งั้น Docker ทำงานไม่ได้
VIRT=$(systemd-detect-virt -c 2>/dev/null || true)
if [ "$VIRT" = "lxc" ]; then echo "ตรวจพบว่าเป็น Proxmox CT (LXC)"; fi
ct_help() {
  echo
  echo "!! Docker ใน CT นี้ทำงานไม่ได้ — ที่ Proxmox: เลือก CT -> Options -> Features -> ติ๊ก nesting และ keyctl"
  echo "   แล้ว Shutdown/Start CT ใหม่ จากนั้นรัน sudo bash ./install.sh อีกครั้ง (ดูคู่มือหัวข้อ \"ติดตั้งใน CT\")"
}

command -v curl >/dev/null 2>&1 || { apt-get update -y && apt-get install -y ca-certificates curl; }

echo "== 1/4 ตรวจ Docker =="
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "ยังไม่มี Docker -> กำลังติดตั้ง (ใช้เวลา 1-3 นาที)"
  apt-get update -y
  apt-get install -y ca-certificates curl
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker >/dev/null 2>&1 || true
docker compose version
if [ "$VIRT" = "lxc" ]; then
  echo "ทดสอบรันคอนเทนเนอร์ใน CT..."
  if ! docker run --rm alpine:3 true; then ct_help; exit 1; fi
fi

echo "== 2/4 สร้างไฟล์ตั้งค่า .env =="
rand() { head -c 4096 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | cut -c1-"$1"; }
ADMIN_PW=""
if [ -f .env ]; then
  echo ".env มีอยู่แล้ว — ใช้ค่าเดิม (ไม่สุ่มใหม่)"
else
  cp .env.example .env
  ADMIN_PW="Nc-$(rand 6)-$(rand 6)-$(rand 4)"
  sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand 32)|" .env
  sed -i "s|^JWT_SECRET=.*|JWT_SECRET=$(rand 64)|" .env
  sed -i "s|^INITIAL_ADMIN_PASSWORD=.*|INITIAL_ADMIN_PASSWORD=$ADMIN_PW|" .env
  IP=$(hostname -I 2>/dev/null | awk '{print $1}' || true)
  [ -n "${IP:-}" ] && sed -i "s|^CORS_ORIGINS=.*|CORS_ORIGINS=http://$IP,http://localhost|" .env
  chmod 600 .env
fi
mkdir -p backups

echo "== 3/4 build และเปิดระบบ (ครั้งแรกใช้เวลา 5-15 นาที) =="
if ! docker compose up -d --build; then
  [ "$VIRT" = "lxc" ] && ct_help
  exit 1
fi

echo "== 4/4 รอให้ระบบพร้อม =="
PORT=$(grep -E '^HTTP_PORT=' .env | cut -d= -f2); PORT=${PORT:-80}
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then OK=1; break; fi
  sleep 5
done
if [ "${OK:-0}" != 1 ]; then
  echo "ระบบยังไม่ตอบ — ดูสาเหตุด้วย:  docker compose logs app --tail 50"; exit 1
fi

IP=$(hostname -I 2>/dev/null | awk '{print $1}' || true)
URL="http://$IP"; [ "$PORT" != 80 ] && URL="$URL:$PORT"
echo
echo "=============================================================="
echo " ติดตั้งเสร็จแล้ว  เปิดเว็บ:  $URL"
if [ -n "$ADMIN_PW" ]; then
  echo " ผู้ใช้ Admin:  admin"
  echo " รหัสผ่านชั่วคราว:  $ADMIN_PW"
  echo " (จดไว้ ระบบจะให้เปลี่ยนรหัสตอนเข้าครั้งแรก)"
fi
echo " สำรองข้อมูลอัตโนมัติทุกวันลงโฟลเดอร์:  $(pwd)/backups"
echo "=============================================================="
