#!/usr/bin/env bash
# ติดตั้ง Next Class บน Ubuntu / Debian (VM หรือ Proxmox CT) รันครั้งแรกครั้งเดียว:   bash ./install.sh
#   (เป็น root อยู่แล้วไม่ต้องมี sudo · ไม่ใช่ root สคริปต์จะเรียก sudo ให้เอง)
# - ลง Docker ถ้ายังไม่มี
# - สร้าง .env พร้อมรหัสผ่านฐานข้อมูล / JWT_SECRET / รหัส Admin แบบสุ่ม
# - build และเปิดระบบ แล้วพิมพ์ที่อยู่เว็บ + รหัส Admin ให้
set -euo pipefail
cd "$(dirname "$0")"
# เป็น root อยู่แล้ว (เช่น Console ของ Proxmox CT) ก็รันได้เลย ไม่ใช่ root ถึงจะขอสิทธิ์ผ่าน sudo ให้เอง
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then exec sudo bash "./$(basename "$0")" "$@"; fi
  echo "ต้องรันในฐานะ root: พิมพ์  su -  ใส่รหัส root แล้วรัน  bash ./$(basename "$0")  อีกครั้ง"; exit 1
fi


# Proxmox CT (LXC) ต้องเปิด Nesting (และ keyctl ถ้าเป็น Unprivileged) ไม่งั้น Docker ทำงานไม่ได้
VIRT=$(systemd-detect-virt -c 2>/dev/null || true)
[ -z "$VIRT" ] && grep -qa "container=lxc" /proc/1/environ 2>/dev/null && VIRT=lxc
if [ "$VIRT" = "lxc" ]; then echo "ตรวจพบว่าเป็น Proxmox CT (LXC)"; fi
ct_help() {
  echo
  echo "!! Docker ใน CT นี้ทำงานไม่ได้ — ที่ Proxmox: เลือก CT -> Options -> Features -> ติ๊ก nesting และ keyctl"
  echo "   แล้ว Shutdown/Start CT ใหม่ จากนั้นรัน bash ./install.sh อีกครั้ง (ดูคู่มือหัวข้อ \"ติดตั้งใน CT\")"
}

command -v curl >/dev/null 2>&1 || { apt-get update -y && apt-get install -y ca-certificates curl; }

echo "== 1/4 ตรวจ Docker =="
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "ยังไม่มี Docker -> กำลังติดตั้งจาก repo ทางการของ Docker (ใช้เวลา 1-3 นาที)"
  # รองรับ Debian (เช่น 13 trixie) และ Ubuntu (เช่น 24.04 noble, 25.04 plucky)
  . /etc/os-release
  case "${ID:-}" in
    debian|ubuntu) ;;
    *) echo "รองรับเฉพาะ Debian หรือ Ubuntu (เครื่องนี้คือ ${ID:-ไม่ทราบ})"; exit 1;;
  esac
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$ID ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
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
  # เพิ่มค่าตั้งค่าใหม่ที่ .env เดิมยังไม่มี
  grep -E '^[A-Z_]+=' .env.example | while IFS= read -r line; do
    grep -q "^${line%%=*}=" .env || echo "$line" >> .env
  done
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
