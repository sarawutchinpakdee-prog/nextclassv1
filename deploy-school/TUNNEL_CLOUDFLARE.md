# เปิดให้เข้า Next Class จากนอกโรงเรียน ด้วย Cloudflare Tunnel

เมื่อทำเสร็จ ครูและนักเรียนเปิด **https://nextclass.rvc.ac.th** ได้จากที่บ้านหรือมือถือ 4G
ส่วนในโรงเรียนยังเข้า `http://192.168.100.133` ได้เหมือนเดิม

```
มือถือ/บ้าน ──https──► Cloudflare ──(อุโมงค์ที่ CT ต่อออกไปเอง)──► cloudflared ──► Caddy :8081 ──► Next Class
ในโรงเรียน ──http───────────────────────────────────────────────────────────► Caddy :80   ──► Next Class
```

- **ไม่ต้องเปิดพอร์ตที่เราเตอร์ ไม่ต้องมี IP จริง** CT เป็นฝ่ายต่อออกไปหา Cloudflare เอง
- **HTTPS ได้อัตโนมัติ** Cloudflare ออกใบรับรองให้ฟรี
- ใช้บัญชี Cloudflare แบบ **ฟรี**
- ใช้เวลาประมาณ 20-30 นาที (ไม่นับเวลารอย้าย DNS ในส่วน ก.)

ทำตามลำดับ: **ก.** โดเมนอยู่บน Cloudflare → **ข.** สร้าง tunnel → **ค.** เปิด tunnel ใน CT → **ง.** ผูกชื่อเว็บ → **จ.** ทดสอบ

---

## ก. ตรวจว่าโดเมน rvc.ac.th อยู่บน Cloudflare หรือยัง

Cloudflare Tunnel ผูกชื่อเว็บได้เฉพาะโดเมนที่ใช้ DNS ของ Cloudflare เท่านั้น
(การไปเพิ่ม CNAME ที่ผู้ให้บริการ DNS เจ้าอื่นใช้ไม่ได้)

**วิธีดู** — บนเครื่อง Windows เปิด PowerShell แล้วพิมพ์

```powershell
nslookup -type=NS rvc.ac.th
```

- ถ้าคำตอบลงท้ายด้วย **`.ns.cloudflare.com`** (เช่น `ada.ns.cloudflare.com`) = อยู่บน Cloudflare แล้ว
  ให้ล็อกอินบัญชี Cloudflare ที่ถือโดเมนนี้อยู่ (ถามฝ่ายไอทีว่าบัญชีไหน) แล้วข้ามไป **ข.**
- ถ้าเป็นชื่ออื่น (เช่นของ ISP, UniNet, THNIC หรือโฮสติ้ง) = **ยังไม่อยู่** ทำ ก.1 ก่อน หรือเลือก ก.2

### ก.1 ย้าย DNS ของ rvc.ac.th มา Cloudflare (ทำครั้งเดียว)

> **ต้องคุยกับผู้ดูแลโดเมนของวิทยาลัยก่อน** การย้ายนี้ย้าย DNS ของทั้งโดเมน (เว็บหลัก อีเมล ฯลฯ)
> ถ้าระเบียน DNS เดิมไม่ครบ อีเมลหรือเว็บหลักของวิทยาลัยอาจใช้ไม่ได้ ห้ามทำเองโดยไม่ได้ตกลงกัน

1. สมัคร/ล็อกอิน <https://dash.cloudflare.com> (ใช้อีเมลของฝ่ายไอทีหรือของวิทยาลัย ไม่ควรใช้อีเมลส่วนตัว)
2. กด **Add a domain** (หรือ **Onboard a domain**) → พิมพ์ `rvc.ac.th` → เลือก **Quick scan for DNS records** → Continue
3. เลือกแพ็กเกจ **Free** ($0) → Continue
4. Cloudflare จะแสดงระเบียน DNS ที่สแกนเจอ **เทียบกับของเดิมให้ครบทุกบรรทัด** โดยเฉพาะ
   `MX` (อีเมล), `TXT` (SPF/ยืนยันโดเมน Google/Microsoft), `A`/`CNAME` ของ `www`, `mail`, ระบบอื่นๆ ของวิทยาลัย
   ขาดอันไหนให้กด **Add record** เพิ่มเอง (ขอรายการจากผู้ให้บริการ DNS เดิม)
   ระเบียนที่เป็นอีเมล/ระบบภายใน ให้ตั้งเป็น **DNS only** (เมฆสีเทา)
5. Cloudflare จะให้ **nameserver 2 ตัว** เช่น `ada.ns.cloudflare.com` และ `bob.ns.cloudflare.com` — จดไว้
6. ผู้ดูแลโดเมนไปเปลี่ยน nameserver ของ `rvc.ac.th` เป็น 2 ตัวนั้น
   โดเมน `.ac.th` จดทะเบียนกับ **THNIC** (<https://www.thnic.co.th>) ผู้ดูแลโดเมนเข้าระบบของ THNIC
   หรือแจ้ง THNIC/ผู้ให้บริการที่จดโดเมนให้ เพื่อเปลี่ยน NS
   (ถ้าโดเมนเปิด **DNSSEC** อยู่ ต้องปิดก่อนเปลี่ยน NS ไม่งั้นทั้งโดเมนจะเข้าไม่ได้ชั่วคราว)
7. รอให้หน้าโดเมนใน Cloudflare ขึ้นสถานะ **Active** (ไม่กี่นาทีถึง 24-48 ชั่วโมง) Cloudflare จะส่งอีเมลแจ้ง
8. แนะนำ: ในโดเมน → **SSL/TLS → Edge Certificates** → เปิด **Always Use HTTPS**

### ก.2 ทางเลือกถ้ายังย้าย rvc.ac.th ไม่ได้

ใช้โดเมนอื่นที่อยู่บน Cloudflare อยู่แล้ว (เช่น `itdev.in.th` ถ้าใช้ Cloudflare) ทำขั้น ข.–จ. เหมือนเดิม
แค่เปลี่ยน Domain ในขั้น ง. เป็นโดเมนนั้น แล้วเมื่อย้าย rvc.ac.th เสร็จค่อยเพิ่ม hostname ใหม่ใน tunnel เดิมได้เลย
(ไม่ต้องสร้าง tunnel ใหม่ ไม่ต้องแก้อะไรใน CT)

---

## ข. สร้าง tunnel ในหน้าเว็บ Cloudflare

1. ไปที่ <https://one.dash.cloudflare.com> (Cloudflare Zero Trust) ด้วยบัญชีเดียวกับที่ถือโดเมน
   - ครั้งแรกจะให้ตั้ง **Team name** (พิมพ์อะไรก็ได้ เช่น `rvc`) และเลือกแพ็กเกจ **Free**
     บางบัญชีขอข้อมูลบัตร แต่แพ็กเกจ Free ไม่เก็บเงิน
2. เมนูซ้าย **Networks → Tunnels** (บางบัญชีชื่อ **Networks → Connectors**) → **Create a tunnel**
3. เลือก **Cloudflared** → Next
4. Tunnel name: `nextclass` → **Save tunnel**
5. หน้า **Install and run a connector** จะมีกล่องคำสั่ง เช่น
   `sudo cloudflared service install eyJhIjoi...ยาวมาก...`
   **คัดลอกคำสั่งในกล่องนั้นทั้งบรรทัด** (กดไอคอนคัดลอกที่มุมกล่อง) — **ไม่ต้อง**ทำตามขั้นติดตั้งในหน้านั้น
   เพราะชุดของเรามี cloudflared ใน docker แล้ว
6. **เปิดหน้านี้ค้างไว้** แล้วไปทำ ค. ใน CT

> ข้อความหลังคำว่า `install` คือ **token** ใครได้ไปก็เอาเว็บไปผูกกับ tunnel นี้ได้ ห้ามส่งในแชต/อีเมล
> ถ้าเผลอเปิดเผย: ในหน้า tunnel กด **Refresh token** แล้วทำขั้น ค. ใหม่

---

## ค. เปิด tunnel ใน CT (ทำใน Proxmox Console)

1. ที่ Proxmox เลือก CT **nextclass** → **Console**
   - ถ้าวางข้อความไม่ได้ ให้กดลูกศรข้างปุ่ม **Console** (มุมขวาบน) → เลือก **xterm.js**
   - วางข้อความใน xterm.js: **Ctrl+Shift+V** หรือคลิกขวา → Paste
2. ล็อกอินด้วย `root` แล้วไปที่โฟลเดอร์ติดตั้ง และอัปเดตโค้ดให้ได้ไฟล์ใหม่ (ข้อมูลไม่หาย)

   ```bash
   cd /opt/nextclass/deploy-school
   bash ./update.sh
   ```

   ถ้าขึ้น `not a git repository` แปลว่าตอนติดตั้งคัดลอกไฟล์มาเป็น zip ให้คัดลอก zip ชุดใหม่มาแตกทับ
   (`unzip -o nextclass.zip -d /opt/nextclass` ไฟล์ `.env` และข้อมูลจะไม่ถูกทับ) แล้วสั่ง `docker compose up -d --build`
3. รันสคริปต์ตั้งค่า tunnel

   ```bash
   bash ./tunnel-setup.sh
   ```

   (ไม่ต้องใส่ `sudo` ถ้าเข้าด้วยผู้ใช้อื่นที่ไม่ใช่ root สคริปต์จะขอสิทธิ์ให้เอง)
4. เมื่อขึ้น `วาง token ...` ให้ **วางคำสั่งที่คัดลอกจากข้อ ข.5** แล้วกด **Enter**
   ตอนวาง **จะไม่เห็นตัวอักษรบนจอ** เป็นเรื่องปกติ (กันคนข้างๆ เห็น) สคริปต์จะดึง token ออกมาเอง
5. รอไม่เกิน 1 นาที ถ้าสำเร็จจะขึ้นกรอบ **`Tunnel ต่อกับ Cloudflare แล้ว`**
   และในหน้า Cloudflare สถานะ tunnel เป็น **HEALTHY** (สีเขียว)

   ถ้าขึ้นว่า **ยังต่อไม่ติด** (มักเพราะไฟร์วอลล์โรงเรียนบล็อก UDP) ให้ลอง

   ```bash
   bash ./tunnel-setup.sh http2
   ```

   แล้วกด Enter เฉยๆ (ใช้ token เดิม) ถ้ายังไม่ได้ ให้ฝ่ายไอทีอนุญาตให้ CT ออกเน็ตไปที่พอร์ต **7844** (TCP และ UDP)

---

## ง. ผูกชื่อเว็บ nextclass.rvc.ac.th เข้ากับ tunnel

กลับไปหน้า Cloudflare ที่เปิดค้างไว้ → กด **Next** (หรือเปิด tunnel `nextclass` → แท็บ **Public Hostname**
ซึ่งบางบัญชีชื่อ **Published application routes**) → **Add a public hostname** แล้วกรอก

| ช่อง | ค่าที่ใส่ |
|---|---|
| Subdomain | `nextclass` |
| Domain | `rvc.ac.th` (เลือกจากรายการ) |
| Path | เว้นว่าง |
| Service · Type | **HTTP** (ไม่ใช่ HTTPS) |
| Service · URL | **`caddy:8081`** |

กด **Save** — Cloudflare จะสร้างระเบียน DNS `nextclass` แบบ CNAME ชี้ไปที่ tunnel ให้เอง **ไม่ต้องไปเพิ่ม DNS เอง**

> **ต้องเป็น `caddy:8081`** ไม่ใช่ `caddy:80` หรือ `192.168.100.133`
> ทางเข้า 8081 เตรียมไว้ให้ tunnel โดยเฉพาะ: ส่ง IP จริงของผู้ใช้ให้ระบบ (ระบบกันเดารหัสผ่านจึงล็อกเฉพาะคนที่เดาผิด
> ไม่ล็อกทุกคนจากนอกโรงเรียนพร้อมกัน) และบอกเบราว์เซอร์ให้ใช้ HTTPS เสมอ
> ถ้าช่อง Domain ไม่มี `rvc.ac.th` แปลว่าโดเมนยังไม่ Active บน Cloudflare บัญชีนี้ (กลับไปส่วน ก.)

---

## กรณี cloudflared อยู่อีกเครื่อง (ไม่ได้รันใน CT nextclass)

ถ้าโรงเรียนมีเครื่องที่รัน cloudflared อยู่แล้ว (เช่นเครื่องที่ใช้เปิด tunnel ให้ระบบอื่นด้วย) ไม่ต้องทำขั้น ค.
cloudflared เครื่องนั้นเรียก `caddy:8081` ไม่ได้ เพราะชื่อนี้ใช้ได้แค่ใน docker ของ CT nextclass (เรียกแล้วจะได้ **502 Bad Gateway**)
ต้องเปิดพอร์ต tunnel ของ CT ให้เครื่องนั้นเข้าได้ และให้ Cloudflare ชี้ไปที่ **IP:พอร์ต ของ CT** แทน

1. หา IP ของเครื่องที่รัน cloudflared (บนเครื่องนั้นพิมพ์ `hostname -I` หรือ `ipconfig` ถ้าเป็น Windows)
2. ใน Console ของ CT nextclass:

   ```bash
   cd /opt/nextclass/deploy-school
   bash ./update.sh
   bash ./tunnel-setup.sh remote
   ```

   - ถามว่า **IP ของเครื่องที่รัน cloudflared** → ใส่ IP จากข้อ 1 (ถ้าไม่แน่ใจ กด Enter = ยอมทุกเครื่องในแลน)
   - ถามว่า **พอร์ต** → กด Enter ใช้ `8081` (หรือเลขที่ตั้งไว้ใน Cloudflare แล้ว แต่ห้ามซ้ำกับ 80)
   - สคริปต์จะเปิดพอร์ตแล้วแสดงค่าที่ต้องใส่ใน Cloudflare
3. ใน Cloudflare → tunnel ของเครื่องนั้น → **Public Hostname** ของ `nextclass.rvc.ac.th` → Edit

   | ช่อง | ค่าที่ใส่ |
   |---|---|
   | Service · Type | **HTTP** |
   | Service · URL | **`192.168.100.133:8081`** (IP ของ CT : พอร์ตจากข้อ 2) |

4. ทดสอบจากเครื่องที่รัน cloudflared: `curl -I http://192.168.100.133:8081` ต้องได้ `HTTP/1.1 200`
   (ถ้าได้ `403` แปลว่า IP ที่ใส่ในข้อ 2 ไม่ตรง รัน `bash ./tunnel-setup.sh remote` ใหม่แล้วกด Enter ตอนถาม IP)

**ต้องเปิดไฟร์วอลล์อะไรเพิ่มไหม**

- ที่เราเตอร์/อินเทอร์เน็ต **ไม่ต้องเปิดอะไร** cloudflared เป็นฝ่ายต่อออกไปหา Cloudflare เอง
- ในแลน ต้องให้ **เครื่อง cloudflared → 192.168.100.133 พอร์ต TCP 8081** ผ่านได้
  ปกติผ่านได้อยู่แล้วถ้าอยู่วงเดียวกัน ถ้าเปิด **Proxmox Firewall** ของ CT ไว้ (CT → Firewall → Options → Firewall = Yes)
  ให้เพิ่มกฎ **Add → Direction in · Action ACCEPT · Protocol tcp · Dest. port 8081 · Source IP เครื่อง cloudflared**
  ถ้าอยู่คนละวง (VLAN) ให้ฝ่ายไอทีอนุญาตเส้นทางนี้ที่ไฟร์วอลล์ภายใน
- พอร์ต 8081 ไม่ต้องเปิดให้ครูทั่วไป และจะตอบ `403` กับเครื่องอื่นที่ไม่ใช่ cloudflared (กันการปลอม IP)

---

## จ. ทดสอบ

1. ปิด Wi-Fi ที่มือถือ (ใช้ 4G/5G) แล้วเปิด **https://nextclass.rvc.ac.th** — ต้องเห็นหน้าเข้าสู่ระบบ และมีรูปกุญแจ
2. ล็อกอินด้วยบัญชี Admin ได้ตามปกติ
3. **ลิงก์/QR ตารางเรียน** ระบบสร้างลิงก์จากที่อยู่เว็บที่เปิดอยู่ตอนนั้น
   ถ้าจะแจกให้นักเรียนเปิดจากบ้าน ให้ **เปิดเว็บผ่าน https://nextclass.rvc.ac.th แล้วค่อยสร้าง/คัดลอก QR**
   (QR ที่สร้างตอนเปิดผ่าน `http://192.168.100.133` จะใช้ได้แค่ในโรงเรียน)

### เรื่องการล็อกอินผ่านโดเมนใหม่

- ระบบเก็บการล็อกอินไว้ในเบราว์เซอร์แยกตามที่อยู่เว็บ ไม่ได้ใช้คุกกี้ข้ามโดเมน
  เปิดครั้งแรกทางโดเมนใหม่จึงต้องล็อกอินใหม่หนึ่งครั้ง (เป็นเรื่องปกติ) ส่วนทาง IP ในโรงเรียนยังล็อกอินค้างไว้เหมือนเดิม
- เว็บกับ API อยู่ที่เดียวกัน ไม่ต้องตั้ง `CORS_ORIGINS` เพิ่ม
- เว็บเปิดสู่อินเทอร์เน็ตแล้ว: **เปลี่ยนรหัส Admin เป็นรหัสที่เดายาก** และให้ครูทุกคนตั้งรหัสของตัวเอง
  ระบบล็อกบัญชีชั่วคราวเมื่อใส่รหัสผิด 5 ครั้ง

---

## คำสั่งที่ใช้ภายหลัง (ใน `/opt/nextclass/deploy-school`)

| ต้องการ | คำสั่ง |
|---|---|
| ดูว่า tunnel ต่ออยู่ไหม | `bash ./tunnel-setup.sh status` |
| cloudflared อยู่อีกเครื่อง: เปิดพอร์ตให้ | `bash ./tunnel-setup.sh remote` |
| ปิดการเข้าจากนอกโรงเรียน | `bash ./tunnel-setup.sh off` |
| เปิดอีกครั้ง (ใช้ token เดิม) | `bash ./tunnel-setup.sh` แล้วกด Enter |
| เปลี่ยน token ใหม่ | `bash ./tunnel-setup.sh` แล้ววาง token ใหม่ |

tunnel เปิดเองทุกครั้งที่ CT รีบูต และ `update.sh` อัปเดต cloudflared ให้ด้วย

## แก้ปัญหา

| อาการ | วิธีแก้ |
|---|---|
| Cloudflare ขึ้น tunnel **INACTIVE / DOWN** | `bash ./tunnel-setup.sh status` ดู log · ลอง `bash ./tunnel-setup.sh http2` · ให้ไอทีเปิดออกพอร์ต 7844 |
| สคริปต์บอก `ไม่รับ token` | คัดลอกใหม่จากหน้า tunnel (Configure → ดูคำสั่งติดตั้ง) แล้วรันใหม่ |
| สคริปต์บอก `Caddyfile ไม่มีพอร์ต 8081` | ยังไม่ได้อัปเดตโค้ด → `bash ./update.sh` ก่อน |
| เปิดเว็บแล้วขึ้น **502 Bad Gateway** (หน้าของ Cloudflare) | cloudflared ใน CT: Service ต้องเป็น `HTTP` + `caddy:8081` · cloudflared อยู่อีกเครื่อง: ต้องเป็น `HTTP` + `192.168.100.133:8081` และรัน `tunnel-setup.sh remote` แล้ว · หรือแอปยังไม่เปิด `docker compose ps` |
| ได้ **Forbidden: tunnel port only** | IP เครื่อง cloudflared ไม่ตรงกับที่ตั้งไว้ → `bash ./tunnel-setup.sh remote` ใหม่ |
| ขึ้น **DNS_PROBE / ไม่พบเว็บไซต์** | โดเมนยังไม่ Active บน Cloudflare หรือ DNS ยังไม่กระจาย รอ 5-30 นาที |
| ขึ้น **Error 524** ตอนสั่งจัดตาราง | Cloudflare ฟรีรอได้ไม่เกิน 100 วินาที ให้ `SOLVER_TIME_LIMIT_SECONDS` ใน `.env` ไม่เกิน 80 แล้ว `docker compose up -d` (หรือสั่งจัดตารางจากในโรงเรียน) |
| ในโรงเรียนเข้าไม่ได้หลังทำ | tunnel ไม่ได้แตะทาง :80 ดู `docker compose ps` และ `docker compose logs caddy --tail 30` |
