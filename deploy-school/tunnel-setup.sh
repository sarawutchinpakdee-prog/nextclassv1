#!/usr/bin/env bash
# เปิด/ปิด Cloudflare Tunnel ให้เข้าเว็บจากนอกโรงเรียนด้วย HTTPS (ดูขั้นตอนใน TUNNEL_CLOUDFLARE.md)
#   bash ./tunnel-setup.sh              วาง token (หรือวางคำสั่งติดตั้งทั้งบรรทัดจาก Cloudflare ก็ได้)
#   bash ./tunnel-setup.sh http2        เหมือนข้างบน แต่บังคับใช้ TCP (ถ้าไฟร์วอลล์โรงเรียนบล็อก UDP)
#   bash ./tunnel-setup.sh remote       cloudflared อยู่อีกเครื่อง: เปิดพอร์ต tunnel ของเครื่องนี้ให้เครื่องนั้นเข้าได้ (ไม่ต้องใช้ token)
#   bash ./tunnel-setup.sh status       ดูว่า tunnel ต่อกับ Cloudflare ติดหรือยัง
#   bash ./tunnel-setup.sh off          ปิด tunnel (ในโรงเรียนยังเข้าได้ตามปกติ)
set -euo pipefail
cd "$(dirname "$0")"
# เป็น root อยู่แล้ว (เช่น Console ของ Proxmox CT) ก็รันได้เลย ไม่ใช่ root ถึงจะขอสิทธิ์ผ่าน sudo ให้เอง
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then exec sudo bash "./$(basename "$0")" "$@"; fi
  echo "ต้องรันในฐานะ root: พิมพ์  su -  ใส่รหัส root แล้วรัน  bash ./$(basename "$0")  อีกครั้ง"; exit 1
fi

[ -f .env ] || { echo "ไม่พบไฟล์ .env — ต้องติดตั้งระบบด้วย ./install.sh ก่อน"; exit 1; }
grep -q "8081" Caddyfile || { echo "ไฟล์ในเครื่องนี้ยังเป็นรุ่นเก่า (Caddyfile ไม่มีพอร์ต 8081) — อัปเดตโค้ดก่อน: bash ./update.sh"; exit 1; }

# ตั้งค่า KEY=VALUE ใน .env (แทนบรรทัดเดิม หรือเพิ่มท้ายไฟล์) โดยไม่ต้องห่วงอักขระพิเศษใน token
set_env() {
  local key="$1" val="$2" tmp
  tmp=$(mktemp)
  awk -v k="$key" -v v="$val" 'BEGIN{d=0} $0 ~ "^"k"=" {print k"="v; d=1; next} {print} END{if(!d) print k"="v}' .env > "$tmp"
  cat "$tmp" > .env && rm -f "$tmp"
  chmod 600 .env
}

wait_connected() {
  echo "กำลังรอให้ tunnel ต่อกับ Cloudflare (สูงสุด 60 วินาที)..."
  for _ in $(seq 1 30); do
    if docker compose logs tunnel 2>/dev/null | grep -q "Registered tunnel connection"; then
      echo
      echo "=================================================================="
      echo " Tunnel ต่อกับ Cloudflare แล้ว (ในหน้า Cloudflare สถานะจะเป็น HEALTHY)"
      echo " ขั้นต่อไปทำในหน้าเว็บ Cloudflare: เพิ่ม Public hostname"
      echo "   Subdomain: nextclass   Domain: rvc.ac.th"
      echo "   Service:   HTTP   ://   caddy:8081      (ต้องเป็น 8081 ไม่ใช่ 80)"
      echo "=================================================================="
      return 0
    fi
    if docker compose logs tunnel 2>/dev/null | grep -qiE "invalid token|Unauthorized|token.*(invalid|malformed)"; then
      echo "!! Cloudflare ไม่รับ token นี้ — คัดลอกใหม่จากหน้า tunnel แล้วรันสคริปต์อีกครั้ง"; return 1
    fi
    sleep 2
  done
  echo "!! ยังต่อไม่ติดภายใน 60 วินาที  ดู log:  docker compose logs tunnel --tail 30"
  echo "   ถ้าเห็น 'failed to dial' หรือ 'timeout' อาจโดนไฟร์วอลล์บล็อก UDP ลอง:  bash ./tunnel-setup.sh http2"
  return 1
}

case "${1:-}" in
  off)
    set_env COMPOSE_PROFILES ""
    set_env TUNNEL_BIND 127.0.0.1
    docker compose up -d --force-recreate caddy >/dev/null 2>&1 || true
    docker compose --profile tunnel stop tunnel >/dev/null 2>&1 || true
    docker compose --profile tunnel rm -f tunnel >/dev/null 2>&1 || true
    echo "ปิด tunnel แล้ว (token ยังเก็บไว้ใน .env เปิดใหม่ได้ด้วย bash ./tunnel-setup.sh แล้วกด Enter)"
    exit 0;;
  remote)
    MYIP=$(hostname -I 2>/dev/null | awk '{print $1}')
    CUR_PORT=$(grep -E '^TUNNEL_PORT=' .env | cut -d= -f2-); CUR_PORT=${CUR_PORT:-8081}
    echo "โหมด cloudflared อยู่อีกเครื่อง (เครื่องนี้ IP ${MYIP:-?})"
    read -r -p "IP ของเครื่องที่รัน cloudflared (เช่น 192.168.100.20) · กด Enter = ยอมทุกเครื่องในแลน: " CF_IP
    read -r -p "พอร์ตที่ cloudflared จะยิงมา [${CUR_PORT}]: " PORT; PORT=${PORT:-$CUR_PORT}
    case "$PORT" in *[!0-9]*|"") echo "!! พอร์ตต้องเป็นตัวเลข"; exit 1;; esac
    HP=$(grep -E '^HTTP_PORT=' .env | cut -d= -f2-); HP=${HP:-80}
    [ "$PORT" = "$HP" ] && { echo "!! พอร์ต $PORT ใช้เป็นทางเข้าของครูในโรงเรียนอยู่แล้ว เลือกเลขอื่น (เช่น 8081)"; exit 1; }
    if [ -n "$CF_IP" ]; then
      echo "$CF_IP" | grep -qE '^[0-9./ ]+$' || { echo "!! IP ไม่ถูกต้อง"; exit 1; }
      ALLOW="$CF_IP"
    else ALLOW=private_ranges; fi
    set_env TUNNEL_BIND 0.0.0.0
    set_env TUNNEL_PORT "$PORT"
    set_env TUNNEL_ALLOWED_IPS "$ALLOW"
    # cloudflared อยู่อีกเครื่องแล้ว ไม่ต้องรันในเครื่องนี้ซ้ำ (ถ้ารันสองที่ด้วย token เดียวกันจะสลับกันตอบ)
    set_env COMPOSE_PROFILES ""
    docker compose --profile tunnel rm -sf tunnel >/dev/null 2>&1 || true
    docker compose up -d --force-recreate caddy
    sleep 3
    CODE=$(curl -s -o /dev/null -w '%{http_code}' -H 'Cf-Connecting-Ip: 127.0.0.1' "http://127.0.0.1:$PORT/api/health" || true)
    echo
    echo "=================================================================="
    if [ "$CODE" = "200" ] || [ "$CODE" = "403" ]; then
      echo " เปิดพอร์ต $PORT ให้ cloudflared อีกเครื่องแล้ว (รับเฉพาะ: $ALLOW)"
    else
      echo " !! พอร์ต $PORT ยังไม่ตอบ (ได้ $CODE)  ดู: docker compose ps  และ  docker compose logs caddy --tail 20"
    fi
    echo " ใน Cloudflare (Public hostname ของ tunnel) ตั้ง Service เป็น"
    echo "   Type: HTTP    URL: ${MYIP:-IP-ของเครื่องนี้}:$PORT"
    echo " ทดสอบจากเครื่อง cloudflared:  curl -I http://${MYIP:-IP-ของเครื่องนี้}:$PORT"
    echo "=================================================================="
    exit 0;;
  status)
    docker compose --profile tunnel ps tunnel
    docker compose --profile tunnel logs tunnel --tail 15
    exit 0;;
  http2) PROTO=http2;;
  "") PROTO=auto;;
  *) echo "ไม่รู้จักคำสั่ง '$1'  ใช้ได้: (ว่าง) | http2 | remote | status | off"; exit 1;;
esac

OLD=$(grep -E '^CLOUDFLARE_TUNNEL_TOKEN=' .env | head -1 | cut -d= -f2- || true)
echo "วาง token ของ Cloudflare Tunnel (หรือวางคำสั่งติดตั้งทั้งบรรทัดจากหน้า Cloudflare ก็ได้) แล้วกด Enter"
echo "  (ในหน้า Console ของ Proxmox วางด้วย Ctrl+Shift+V หรือคลิกขวา -> Paste · ตัวอักษรจะไม่แสดงบนจอ ปกติ)"
[ -n "$OLD" ] && echo "  มี token เดิมอยู่แล้ว: กด Enter เฉยๆ เพื่อใช้ token เดิม"
read -r -s -p "> " INPUT; echo
# ดึงเฉพาะ token (ข้อความ base64 ที่ขึ้นต้นด้วย eyJ) ออกจากสิ่งที่วาง
TOKEN=$(printf '%s' "$INPUT" | grep -oE 'eyJ[A-Za-z0-9+/=_-]{40,}' | head -1 || true)
if [ -z "$TOKEN" ]; then
  if [ -z "$INPUT" ] && [ -n "$OLD" ]; then TOKEN="$OLD"
  else echo "!! ไม่พบ token ในข้อความที่วาง (token ยาวมากและขึ้นต้นด้วย eyJ) ลองคัดลอกใหม่"; exit 1; fi
fi
echo "ได้ token แล้ว (ยาว ${#TOKEN} ตัวอักษร ลงท้ายด้วย ...${TOKEN: -6})"

set_env CLOUDFLARE_TUNNEL_TOKEN "$TOKEN"
set_env COMPOSE_PROFILES tunnel
set_env CLOUDFLARE_TUNNEL_PROTOCOL "$PROTO"
# cloudflared รันใน docker เครื่องนี้: ไม่ต้องเปิดพอร์ต tunnel ออกวงแลน
set_env TUNNEL_BIND 127.0.0.1
set_env TUNNEL_ALLOWED_IPS private_ranges

echo "== เปิด tunnel และโหลดการตั้งค่า Caddy ใหม่ =="
docker compose up -d
# Caddyfile ถูก mount เข้าไป ถ้าเพิ่งอัปเดตไฟล์ต้องให้ Caddy อ่านใหม่
docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || docker compose restart caddy
docker compose up -d --force-recreate caddy tunnel
wait_connected
