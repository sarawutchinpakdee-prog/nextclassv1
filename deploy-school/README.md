# คู่มือติดตั้ง Next Class บนเซิร์ฟเวอร์ Proxmox ของโรงเรียน

ชุดนี้ย้ายเว็บจาก Render + Supabase (ฟรี, ช้า, หลับเมื่อไม่มีคนใช้) มารันบนเครื่องของโรงเรียนเอง
ครูเข้าจากเครือข่ายโรงเรียนได้เร็ว และเลือกเปิดให้เข้าจากนอกโรงเรียนด้วย HTTPS ได้

```
ครู (เบราว์เซอร์) ──► http://IP-เครื่อง  ──► Caddy (พอร์ต 80, บีบอัดไฟล์)
                                           └► แอป Next Class (API + หน้าเว็บ ที่อยู่เดียวกัน)
                                                └► PostgreSQL 17 (ข้อมูลอยู่ในเครื่องนี้)
                     ทุกวัน 02:30 น. ──► สำรองฐานข้อมูลลงโฟลเดอร์ backups/ (เก็บ 14 วัน)
(ไม่บังคับ) จากนอกโรงเรียน ──► https://nextclass.โดเมน ──► Cloudflare Tunnel ──► Caddy
```

ใช้เวลาทั้งหมดประมาณ 45-60 นาที ทำครั้งเดียว

| ไฟล์ | ใช้ทำอะไร |
|---|---|
| `install.sh` | ติดตั้งครั้งแรก: ลง Docker, สุ่มรหัสผ่าน, เปิดระบบ |
| `migrate-from-supabase.sh` | ย้ายข้อมูลทั้งหมดจากเว็บเดิม (Supabase) มาเครื่องนี้ |
| `backup-now.sh` | สำรองข้อมูลทันที |
| `restore.sh` | คืนค่าข้อมูลจากไฟล์สำรอง |
| `update.sh` | อัปเดตเป็นโค้ดล่าสุดจาก GitHub |
| `tunnel-setup.sh` | (ไม่บังคับ) เปิด/ปิด Cloudflare Tunnel ให้เข้าจากนอกโรงเรียน ดู `TUNNEL_CLOUDFLARE.md` |
| `docker-compose.yml`, `Caddyfile`, `.env.example` | การตั้งค่าระบบ (ปกติไม่ต้องแก้) |

---

## ขั้นที่ 1 · เตรียมไฟล์ติดตั้ง Ubuntu ใน Proxmox

1. เข้า `https://pve.itdev.in.th:8006` ด้วยผู้ใช้ `user01` (Realm: **Proxmox VE authentication server**)
2. แผงซ้าย: **Datacenter → pve → local (pve)** → เมนู **ISO Images** → ปุ่ม **Download from URL**
3. URL: ไปที่ <https://releases.ubuntu.com/24.04/> คลิกขวาที่ไฟล์ **`ubuntu-24.04.x-live-server-amd64.iso`** → คัดลอกลิงก์ มาวาง
   → กด **Query URL** → **Download** (รอสักครู่จนขึ้น `TASK OK`)

> ถ้าไม่มีปุ่ม Download หรือสร้าง VM ไม่ได้ แปลว่า `user01` ยังไม่มีสิทธิ์ ให้ผู้ดูแล Proxmox เพิ่มสิทธิ์
> `PVEVMAdmin` บน pool `ai-pool` และ `PVEDatastoreUser` บน storage `local` กับ `local-lvm`
> (และ `Datastore.AllocateTemplate` บน `local` สำหรับดาวน์โหลด ISO)

## ขั้นที่ 2 · สร้าง VM

กดปุ่ม **Create VM** (มุมขวาบน) แล้วกรอกทีละแท็บ:

| แท็บ | ค่าที่ใส่ |
|---|---|
| General | Name: `nextclass` · Resource Pool: `ai-pool` · ติ๊ก **Start at boot** (ต้องกด Advanced ด้านล่างก่อน) |
| OS | ISO image: ไฟล์ Ubuntu ที่โหลดไว้ · Type: Linux |
| System | ค่าเดิม · ติ๊ก **Qemu Agent** |
| Disks | Storage: `local-lvm` · Disk size: **40** GB · ติ๊ก Discard และ SSD emulation |
| CPU | Cores: **4** · Type: **host** |
| Memory | **8192** MB (ขั้นต่ำ 4096) |
| Network | Bridge: `vmbr0` · Model: VirtIO |

กด **Finish** → เลือก VM `nextclass` → **Start** → **Console**

> ทรัพยากรด้านบนพอสำหรับครูทั้งโรงเรียนและการจัดตาราง (ตัวจัดตารางใช้ CPU 4 core ตามค่า `SOLVER_NUM_WORKERS=4`)
> อยากใช้ **CT (LXC)** แทน VM ก็ได้ ประหยัด RAM และติดตั้งเร็วกว่า ดูหัวข้อ **ทางเลือก: ติดตั้งใน CT** ด้านล่าง แล้วข้ามขั้นที่ 2-3

## ขั้นที่ 3 · ติดตั้ง Ubuntu Server (ใน Console)

กด Enter ไปตามค่าเดิม ยกเว้นข้อเหล่านี้:

1. **Network**: แนะนำให้ใช้ IP คงที่ เลือกการ์ด `ens18` → Edit IPv4 → **Manual**
   ใส่ Subnet / Address / Gateway / DNS ตามที่ฝ่ายไอทีของโรงเรียนให้ (เช่น Address `192.168.1.50`)
   (หรือใช้ DHCP แล้วให้ฝ่ายไอทีจอง IP ให้เครื่องนี้ในเราเตอร์)
2. **Storage**: Use an entire disk (ค่าเดิม)
3. **Profile**: ตั้งชื่อเครื่อง `nextclass`, ชื่อผู้ใช้ เช่น `teacher`, และรหัสผ่าน (จดไว้)
4. **SSH**: ติ๊ก **Install OpenSSH server**
5. Featured snaps: ไม่ต้องเลือกอะไร (ไม่ต้องเลือก docker ตรงนี้)

ติดตั้งเสร็จกด **Reboot Now** (ถ้าค้างที่ข้อความให้ถอดแผ่น กด Enter)
หลังเข้าเครื่องได้ ลงตัวช่วยของ Proxmox:

```bash
sudo apt update && sudo apt install -y qemu-guest-agent git && sudo systemctl start qemu-guest-agent
```

## ทางเลือก: ติดตั้งใน CT (LXC) แทน VM

CT ใช้ kernel ร่วมกับ Proxmox จึงเบากว่า VM (กิน RAM น้อยกว่า, เปิดเครื่องไม่กี่วินาที) และรัน Docker ได้
ถ้าเปิด **Nesting** ให้ ทำแทนขั้นที่ 2-3 ดังนี้ แล้วไปต่อขั้นที่ 4

**1) เลือกเทมเพลต** · ใช้ **`debian-13-standard`** (แนะนำ: เสถียร รองรับระยะยาว) ซึ่งมีในเครื่องแล้วที่ **local (pve) → CT Templates**
(ทางเลือก: `ubuntu-25.04-standard` ใช้ได้ ขั้นตอนเหมือนกัน แต่รุ่นนี้หมดอายุซัพพอร์ตแล้วตั้งแต่ ม.ค. 2026 จึงไม่ได้รับอัปเดตความปลอดภัย · ไม่ควรใช้ rockylinux หรือ turnkey เพราะสคริปต์รองรับเฉพาะ Debian/Ubuntu)

**2) Create CT** (ปุ่มมุมขวาบน ข้าง Create VM)

| แท็บ | ค่าที่ใส่ |
|---|---|
| General | Hostname: `nextclass` · Resource Pool: `ai-pool` · ตั้ง Password ของ root · ติ๊ก **Unprivileged container** และ **Nesting** (ค่าเดิมติ๊กไว้แล้ว ห้ามเอาออก) |
| Template | `debian-13-standard_13.6-1` |
| Disks | Storage: `local-lvm` · Disk size: **40** GB |
| CPU | Cores: **4** |
| Memory | Memory **6144** MB (ขั้นต่ำ 4096) · Swap **1024** MB |
| Network | Bridge `vmbr0` · IPv4: **Static** เช่น `192.168.1.50/24` + Gateway (ตามที่ฝ่ายไอทีให้) หรือ DHCP |
| DNS | ค่าเดิม (ใช้ของ Proxmox) |

ที่หน้า Confirm **อย่าเพิ่งติ๊ก Start after created** → Finish

**3) เปิด keyctl** · เลือก CT → **Options → Features → Edit** → ติ๊ก **keyctl** และ **nesting** → OK
แล้วที่ **Options → Start at boot** → Yes · จากนั้นกด **Start**

> ถ้าช่อง Features แก้ไม่ได้ (สีเทา) ให้ผู้ดูแล Proxmox ช่วยติ๊กให้ หรือรันบนเครื่อง Proxmox: `pct set <เลข CT> --features nesting=1,keyctl=1`

**4) เตรียมเครื่อง** · กด **Console** เข้าด้วย `root` และรหัสที่ตั้งไว้:

```bash
apt update && apt full-upgrade -y && apt install -y sudo git curl openssh-server
adduser teacher                 # ตั้งรหัสผ่าน ส่วนคำถามอื่นกด Enter ผ่านได้
usermod -aG sudo teacher        # ให้ใช้ sudo ได้
ip -4 addr show eth0            # ดู IP ของ CT (ถ้าใช้ DHCP)
```

เทมเพลต Debian ไม่มี `sudo`/`curl`/`git` มาให้ คำสั่งด้านบนลงให้ครบ และ Debian ไม่ให้ root เข้าทาง ssh ด้วยรหัสผ่าน
จึงสร้างผู้ใช้ `teacher` ไว้ ssh (ขั้นที่ 4 ใช้ `ssh teacher@IP-ของ-CT`)
จากนั้นทำขั้นที่ 4 เป็นต้นไปตามปกติ: `install.sh` ลง Docker จาก repo ทางการของ Docker สำหรับ Debian 13 ให้เอง
ตรวจเองว่าอยู่ใน CT และทดสอบว่า Docker รันได้ก่อนติดตั้ง ไม่ต้องลง `qemu-guest-agent` ใน CT
(ถ้าจะรันจาก Console ในฐานะ root เลยก็ได้: `bash ./install.sh` ไม่ต้องมี sudo)

**ข้อควรระวังของ CT**

- **ต้องเป็น Unprivileged + Nesting + keyctl** ถ้าขาดอันใด `install.sh` จะหยุดพร้อมบอกวิธีแก้ อย่าแก้ด้วยการเปลี่ยนเป็น Privileged (ปลอดภัยน้อยกว่า)
- **AppArmor**: ถ้า build ผ่านแต่คอนเทนเนอร์เปิดไม่ได้ และ log มีคำว่า `permission denied` กับ `apparmor` หรือ
  `net.ipv4.ip_unprivileged_port_start` แปลว่า Proxmox ยังไม่ได้อัปเดตแพ็กเกจ LXC ให้รับ Docker รุ่นใหม่
  ให้ผู้ดูแลอัปเดต Proxmox (`apt update && apt full-upgrade` บนเครื่อง pve) แล้วรีสตาร์ต CT
  ถ้ายังไม่หาย ทางที่ง่ายที่สุดคือย้ายไปใช้ VM (ขั้นที่ 2-3)
- **สำรองข้อมูล**: ข้อมูลฐานข้อมูลอยู่ในดิสก์ของ CT (Docker volume) และไฟล์สำรองรายวันอยู่ใน `backups/` ใน CT เดียวกัน
  ตั้ง **Datacenter → Backup → Add** ให้ CT นี้ (Mode: **Snapshot**, รายสัปดาห์) ไปยัง storage อื่นถ้ามี และคัดลอก `backups/` ออกนอกเครื่องเป็นระยะ
  (ไฟล์ `.dump` รายวันกู้ได้แน่นอนกว่า snapshot ที่ถ่ายขณะฐานข้อมูลกำลังเขียน)
- **RAM**: ถ้าจัดตารางแล้วแอปรีสตาร์ตเอง ให้เพิ่ม Memory ของ CT (Resources → Memory) ปรับได้ทันทีไม่ต้องรีบูต
- ถ้าไม่แน่ใจ **VM ปลอดภัยและแก้ปัญหาง่ายกว่า** CT เหมาะเมื่อ RAM ของเครื่อง Proxmox มีจำกัด

## ขั้นที่ 4 · เชื่อมต่อเข้าเครื่องจาก Windows

เปิด **PowerShell** บนเครื่องตัวเอง (คัดลอก/วางคำสั่งได้สะดวกกว่า Console):

```powershell
ssh teacher@192.168.1.50
```

(ครั้งแรกพิมพ์ `yes` แล้วใส่รหัสผ่านของ Ubuntu) — คำสั่งต่อจากนี้พิมพ์ในหน้าต่างนี้

## ขั้นที่ 5 · นำโค้ดขึ้นเครื่อง

**ทางเลือก A (แนะนำ): ดึงจาก GitHub** — อัปเดตทีหลังได้ด้วย `update.sh`

```bash
git clone https://github.com/sarawutchinpakdee-prog/nextclass.git
cd nextclass/deploy-school
```

ถ้า repo เป็น private ระบบจะถามชื่อผู้ใช้และรหัส: ใช้ชื่อ GitHub และ
**Personal access token** (GitHub → Settings → Developer settings → Fine-grained tokens → อนุญาต Contents: Read-only ให้ repo นี้) แทนรหัสผ่าน

**ทางเลือก B: คัดลอกจากเครื่อง Windows** — ใน PowerShell ที่โฟลเดอร์โปรเจกต์ (`Desktop\next classv2`):

```powershell
git archive -o nextclass.zip HEAD
scp nextclass.zip teacher@192.168.1.50:~
```

แล้วบนเซิร์ฟเวอร์: `sudo apt install -y unzip && unzip nextclass.zip -d nextclass && cd nextclass/deploy-school`
(ทางนี้ `update.sh` ใช้ไม่ได้ ต้องคัดลอกใหม่ทุกครั้งที่อัปเดต)

## ขั้นที่ 6 · ติดตั้งและเปิดระบบ

```bash
bash ./install.sh
```

สคริปต์จะลง Docker, สร้างไฟล์ `.env` พร้อมรหัสผ่านฐานข้อมูล / คีย์ลงชื่อเข้าใช้ / รหัส Admin แบบสุ่ม แล้ว build ระบบ
(ครั้งแรก 5-15 นาที) เมื่อเสร็จจะแสดง:

```
 ติดตั้งเสร็จแล้ว  เปิดเว็บ:  http://192.168.1.50
 ผู้ใช้ Admin:  admin
 รหัสผ่านชั่วคราว:  Nc-xxxxxx-xxxxxx-xxxx
```

**จดรหัสชั่วคราวไว้** เปิดเว็บจากเครื่องไหนก็ได้ในโรงเรียน เข้าด้วย `admin` ระบบจะบังคับให้ตั้งรหัสใหม่

### เปิด AI Copilot (ถ้าต้องการ)

คัดลอก 3 บรรทัด `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL` จาก `backend\.env` บนเครื่อง Windows มาใส่:

```bash
nano .env                     # แก้แล้วกด Ctrl+O, Enter, Ctrl+X
docker compose up -d     # ให้ระบบอ่านค่าใหม่
```

### ชื่อเว็บแทน IP (ไม่บังคับ)

ให้ฝ่ายไอทีเพิ่ม DNS ในเครือข่ายโรงเรียน (เช่น `nextclass.itdev.in.th` หรือ `nextclass.school.local` → `192.168.1.50`)
ครูก็พิมพ์ชื่อนั้นแทน IP ได้ ไม่ต้องแก้อะไรในระบบ

## ขั้นที่ 7 · ย้ายข้อมูลจากเว็บเดิม (Supabase)

1. Supabase → โปรเจกต์ของเรา → ปุ่ม **Connect** → เลือก **Session pooler** → คัดลอก URI
   แล้วแทน `[YOUR-PASSWORD]` ด้วยรหัสผ่านฐานข้อมูล (ตัวเดียวกับที่ใส่ใน Render)
2. บนเซิร์ฟเวอร์:

```bash
bash ./migrate-from-supabase.sh
```

วาง URI เมื่อถูกถาม (ไม่แสดงตอนพิมพ์) สคริปต์จะสำรองข้อมูลเครื่องนี้ก่อน → ดึงทุกตารางจาก Supabase →
นำเข้า → ตรวจจำนวนแถวทุกตาราง (ต้องขึ้น `ตรงกันทุกตาราง`)

**หลังย้าย** บัญชีผู้ใช้ทั้งหมดมาจากเว็บเดิม: Admin ใช้ชื่อ/รหัสเดิม (รหัสสุ่มจากขั้นที่ 6 ใช้ไม่ได้แล้ว)
ข้อมูลบน Supabase ไม่ถูกลบ ปิด Render/Vercel ได้เมื่อแน่ใจว่าเครื่องโรงเรียนใช้งานได้ดี

> ทางสำรอง (ถ้าสคริปต์ด้านบนใช้ไม่ได้): `pg_dump` จาก Supabase เป็นไฟล์ `.dump` วางใน `backups/` แล้ว `bash ./restore.sh backups/ไฟล์.dump`

## ขั้นที่ 8 · (ไม่บังคับ) เปิดให้เข้าจากนอกโรงเรียนด้วย HTTPS — Cloudflare Tunnel

ไม่ต้องเปิดพอร์ตที่เราเตอร์ ไม่ต้องมี IP จริง ต้องมี **โดเมนที่อยู่บน Cloudflare** (เช่น `rvc.ac.th`) และบัญชี Cloudflare ฟรี
ขั้นตอนละเอียดทีละขั้นอยู่ใน **[TUNNEL_CLOUDFLARE.md](TUNNEL_CLOUDFLARE.md)** สรุปสั้นๆ:

1. ตรวจ/ย้าย DNS ของโดเมนมา Cloudflare
2. <https://one.dash.cloudflare.com> → **Networks → Tunnels → Create a tunnel** → Cloudflared → ชื่อ `nextclass` → คัดลอกคำสั่งติดตั้ง
3. บนเซิร์ฟเวอร์ `bash ./tunnel-setup.sh` แล้ววางคำสั่งนั้น (สคริปต์ดึง token และเปิด tunnel ให้)
4. กลับไปที่ Cloudflare → **Public Hostname → Add**: Subdomain `nextclass` · Domain `rvc.ac.th` · Service **HTTP** · URL **`caddy:8081`**
5. เปิด `https://nextclass.rvc.ac.th` จากมือถือ (4G) ได้เลย

ถ้า cloudflared รันอยู่**อีกเครื่อง**ในแลน ข้ามข้อ 3 แล้วใช้ `bash ./tunnel-setup.sh remote` และให้ข้อ 4 ชี้ไปที่ `192.168.100.133:8081` แทน (ดูหัวข้อ "กรณี cloudflared อยู่อีกเครื่อง" ใน TUNNEL_CLOUDFLARE.md)

> ถ้าต้องการให้เฉพาะคนในโรงเรียน ข้ามขั้นนี้ไปได้เลย

---

## การใช้งานประจำ (พิมพ์ในโฟลเดอร์ `nextclass/deploy-school`)

เข้าเป็น root (เช่น Console ของ CT) พิมพ์ตามตารางได้เลย ถ้าเข้าเป็นผู้ใช้อื่น ให้ใส่ `sudo` หน้าคำสั่ง `docker` (สคริปต์ `.sh` ขอสิทธิ์ให้เอง)

| ต้องการ | คำสั่ง |
|---|---|
| ดูสถานะ | `docker compose ps` |
| ดู error ล่าสุดของเว็บ | `docker compose logs app --tail 50` |
| สำรองข้อมูลทันที | `bash ./backup-now.sh` |
| ดูไฟล์สำรอง | `ls -lh backups` |
| คืนค่าข้อมูล | `bash ./restore.sh backups/nextclass-YYYYmmdd-HHMMSS.dump` |
| อัปเดตโค้ดใหม่ | `bash ./update.sh` |
| รีสตาร์ตระบบ | `docker compose restart` |
| ลืมรหัส Admin | `docker compose exec app python -m app.create_admin --username admin --reset --generate` |

- ระบบเปิดเองเมื่อเครื่องรีบูต (VM ตั้ง Start at boot, Docker ตั้ง restart อัตโนมัติ)
- **สำรองนอกเครื่อง**: ไฟล์ใน `backups/` อยู่ใน VM เดียวกัน ถ้าดิสก์เสียจะหายด้วย ควรคัดลอกออกเป็นระยะ เช่นจาก Windows:
  `scp -r teacher@192.168.1.50:~/nextclass/deploy-school/backups .`
  หรือตั้ง **Backup** ของ VM ใน Proxmox (Datacenter → Backup → Add, รายสัปดาห์) ถ้ามี storage สำรอง
- ไฟล์ `.env` เก็บรหัสผ่านทั้งหมด อย่าส่งต่อหรืออัปขึ้น GitHub (ถูกกันไว้ใน `.gitignore` แล้ว)
- เปลี่ยนเวลาสำรอง / จำนวนวันที่เก็บ: แก้ `BACKUP_TIME`, `BACKUP_KEEP_DAYS` ใน `.env` แล้ว `docker compose up -d`

## แก้ปัญหาที่พบบ่อย

| อาการ | วิธีแก้ |
|---|---|
| เปิดเว็บไม่ขึ้นเลย | ping IP เครื่องได้ไหม · `docker compose ps` ทุกตัวต้อง Up · เครื่องครูอยู่วงแลนเดียวกันหรือไม่ |
| ขึ้น 502 Bad Gateway | แอปกำลังเริ่มหรือล้ม → `docker compose logs app --tail 50` |
| `install.sh` แจ้งว่า Docker ใน CT ทำงานไม่ได้ | เปิด nesting + keyctl ที่ Options → Features แล้ว Shutdown/Start CT ใหม่ (ดูหัวข้อติดตั้งใน CT) |
| `install.sh` หยุดตอน build | อินเทอร์เน็ตของเครื่องถูกบล็อก → ให้ไอทีอนุญาต `pypi.org`, `registry.npmjs.org`, `docker.io`, `download.docker.com` |
| พอร์ต 80 ถูกใช้แล้ว | ใน `.env` ตั้ง `HTTP_PORT=8080` → `docker compose up -d` → เข้า `http://IP:8080` |
| ย้ายข้อมูลแล้วต่อ Supabase ไม่ได้ | ใช้ URI แบบ **Session pooler** พอร์ต 5432 และใส่รหัสผ่านถูกต้อง |
| จัดตารางช้า | เพิ่ม CPU ของ VM (Hardware → Processors) แล้วตั้ง `SOLVER_NUM_WORKERS` ให้เท่าจำนวน core |
