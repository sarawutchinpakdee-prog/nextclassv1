# ขึ้นเว็บฟรี: Vercel (หน้าเว็บ) + Render (API) + Supabase (ฐานข้อมูล)

```
ผู้ใช้ ──► Vercel  (หน้าเว็บ React, frontend/)
              │  เรียก API ที่ VITE_API_URL
              ▼
           Render  (FastAPI + CP-SAT solver, backend/)  ──►  Supabase PostgreSQL (DATABASE_URL)
```

ทำตามลำดับ 1 → 2 → 3 → 4 ใช้เวลาประมาณ 20–30 นาที ทุกขั้นต้องล็อกอินบัญชีของคุณเอง
**ห้ามใส่คีย์หรือรหัสผ่านจริงลงไฟล์ใน repo** ใส่เฉพาะในช่อง Environment ของแต่ละเว็บเท่านั้น

---

## ขั้นที่ 0 — เตรียม
* โค้ดล่าสุดอยู่บน GitHub แล้ว: `sarawutchinpakdee-prog/nextclass` (branch `main`)
* เตรียมรหัสผ่านที่จะใช้ 2 ชุด (จดไว้ในที่ปลอดภัย ไม่ต้องส่งให้ใคร)
  1. รหัสผ่านฐานข้อมูล Supabase (ให้ Supabase สุ่มให้ก็ได้)
  2. รหัสผ่าน Admin คนแรกของเว็บ (อย่างน้อย 12 ตัว ห้ามใช้ `admin999`)

---

## ขั้นที่ 1 — Supabase (ฐานข้อมูล)
1. เข้า https://supabase.com → **Start your project** → ล็อกอินด้วย GitHub
2. กด **New project**
   * Name: `nextclass`
   * Database Password: กด **Generate a password** แล้ว **คัดลอกเก็บไว้** (ใช้ในข้อ 4)
   * Region: **Southeast Asia (Singapore)** (ให้ตรงกับ Render จะเร็วที่สุด)
   * กด **Create new project** รอ 1–2 นาที
3. ที่ด้านบนของหน้าโปรเจกต์ กดปุ่ม **Connect**
4. แท็บ **Connection String** → Type: **URI** → Method: เลือก **Session pooler** (สำคัญ: อย่าใช้ "Direct connection" เพราะ Render ฟรีต่อแบบ IPv6 ไม่ได้)
   * จะได้หน้าตาแบบนี้
     `postgresql://postgres.abcdefghijk:[YOUR-PASSWORD]@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres`
   * คัดลอกมา แล้วแทน `[YOUR-PASSWORD]` ด้วยรหัสผ่านจากข้อ 2 (ลบวงเล็บ `[ ]` ออกด้วย)
   * ถ้ารหัสผ่านมีอักขระพิเศษ เช่น `@ # / ? %` ให้แปลงก่อน (`@`→`%40`, `#`→`%23`, `/`→`%2F`, `?`→`%3F`, `%`→`%25`) หรือกด Reset password ให้เป็นตัวอักษร/ตัวเลขล้วน
   * ข้อความทั้งบรรทัดนี้คือค่า **`DATABASE_URL`** (ใช้ในขั้นที่ 2) — ถือเป็นความลับ
5. ไม่ต้องสร้างตารางเอง ระบบสร้างให้อัตโนมัติตอน API เริ่มทำงานครั้งแรก

---

## ขั้นที่ 2 — Render (API + ตัวจัดตาราง)
1. เข้า https://dashboard.render.com → ล็อกอินด้วย GitHub (อนุญาตให้ Render เห็น repo `nextclass`)
2. กด **New +** → **Blueprint**
3. เลือก repo **sarawutchinpakdee-prog/nextclass** → **Connect**
4. Blueprint Name: `nextclass` · Branch: `main` → Render อ่านไฟล์ `render.yaml` และจะสร้าง web service ชื่อ **`next-class-api`** (ฟรี, Singapore)
5. Render จะถามค่าที่ต้องกรอกเอง (Environment Variables) ใส่ตามตารางนี้

   | ชื่อ | ใส่อะไร |
   |---|---|
   | `DATABASE_URL` | URI จาก Supabase ขั้นที่ 1 ข้อ 4 (ใส่รหัสผ่านแล้ว) |
   | `CORS_ORIGINS` | ที่อยู่เว็บบน Vercel เช่น `https://nextclass.vercel.app` (ยังไม่รู้ให้ใส่แบบนี้ไปก่อน แล้วแก้ในขั้นที่ 4) — ไม่มี `/` ท้าย ห้ามใส่ `*` |
   | `INITIAL_ADMIN_USERNAME` | ชื่อผู้ใช้ Admin คนแรก เช่น `admin` |
   | `INITIAL_ADMIN_PASSWORD` | รหัสผ่าน Admin คนแรก อย่างน้อย 12 ตัว (**ห้ามใช้ `admin999`**) ระบบจะบังคับให้เปลี่ยนตอนเข้าครั้งแรก |
   | `AI_BASE_URL` | ที่อยู่บริการ AI แบบ OpenAI-compatible เช่น `https://api.tokenme.limited/api/v1` (ไม่ใช้ AI ปล่อยว่าง) |
   | `AI_API_KEY` | คีย์ของบริการ AI (ไม่ใช้ AI ปล่อยว่าง = ผู้ช่วยแบบกฎในตัว) |
   | `AI_MODEL` | ชื่อโมเดลที่บริการนั้นรองรับ |

   ค่าที่ **ไม่ต้องกรอก** (ไฟล์ตั้งให้แล้ว): `ENVIRONMENT=production`, `PYTHON_VERSION`, `AI_PROVIDER=auto`, `SOLVER_*`
   และ **`JWT_SECRET` Render สุ่มค่ายาวให้อัตโนมัติ** (ถ้าอยากตั้งเอง ต้องยาวอย่างน้อย 32 ตัว)
6. กด **Apply** แล้วรอ Build ประมาณ 3–6 นาที (ติดตั้ง OR-Tools)
7. เมื่อขึ้น **Live** ให้คัดลอกที่อยู่ของ service ด้านบน เช่น `https://next-class-api.onrender.com`
8. ทดสอบ: เปิด `https://next-class-api.onrender.com/api/health` ต้องเห็น `"status":"ok"` และ `"database":"postgresql"`
   * ถ้า Deploy ล้ม ให้ดูแท็บ **Logs** — ข้อความ "ENVIRONMENT=production แต่การตั้งค่าไม่ปลอดภัย" จะบอกว่าค่าไหนผิด

---

## ขั้นที่ 3 — Vercel (หน้าเว็บ)
1. เข้า https://vercel.com → ล็อกอินด้วย GitHub
2. กด **Add New…** → **Project** → ที่ repo **nextclass** กด **Import**
3. หน้าตั้งค่าโปรเจกต์
   * Project Name: `nextclass` (ชื่อนี้จะกลายเป็น `https://nextclass.vercel.app` ถ้าชื่อซ้ำ Vercel จะเติมคำต่อท้าย)
   * **Root Directory: กด Edit → เลือก `frontend`** (สำคัญ)
   * Framework Preset: **Vite** (ขึ้นเองจาก `frontend/vercel.json`) Build/Output ไม่ต้องแก้
   * เปิด **Environment Variables** แล้วเพิ่ม 1 ตัว
     * Key: `VITE_API_URL`
     * Value: ที่อยู่ Render จากขั้นที่ 2 ข้อ 7 เช่น `https://next-class-api.onrender.com` (ไม่มี `/` ท้าย ไม่มี `/api`)
4. กด **Deploy** รอ 1–2 นาที → กด **Continue to Dashboard** → คัดลอกที่อยู่ใน **Domains** เช่น `https://nextclass.vercel.app`

> `VITE_API_URL` ถูกฝังลงในหน้าเว็บตอน build ถ้าแก้ค่าภายหลัง ต้องไปที่ Deployments → ⋯ → **Redeploy** ทุกครั้ง
> ห้ามใส่คีย์ AI หรือรหัสใดๆ ใน Vercel เพราะค่า `VITE_*` ทุกตัวคนทั่วไปเปิดดูได้

---

## ขั้นที่ 4 — เชื่อมสองฝั่ง (CORS) และเข้าใช้ครั้งแรก
1. กลับไปที่ Render → service `next-class-api` → **Environment**
2. แก้ `CORS_ORIGINS` ให้ตรงกับที่อยู่ Vercel จริงจากขั้นที่ 3 ข้อ 4 (มีหลายที่อยู่ให้คั่นด้วย `,`) → **Save, rebuild, and deploy**
   * อยากให้ลิงก์ Preview ของ Vercel ใช้ได้ด้วย เพิ่มตัวแปร `CORS_ORIGIN_REGEX` = `https://nextclass-.*\.vercel\.app` (ไม่บังคับ)
3. เปิดเว็บ Vercel → เข้าสู่ระบบด้วย `INITIAL_ADMIN_USERNAME` / `INITIAL_ADMIN_PASSWORD` → ระบบบังคับให้ตั้งรหัสผ่านใหม่ทันที
4. หลังเข้าได้แล้ว กลับไปที่ Render → Environment → **ลบ `INITIAL_ADMIN_PASSWORD` ออก** (ปลอดภัยกว่า; ระบบจะไม่ใช้ค่านี้อีกเมื่อมีบัญชีแล้วอยู่ดี)
5. ในเว็บ: นำเข้าข้อมูล CSV 7 ไฟล์ (หรือโหลดข้อมูลตัวอย่าง) → สร้างตาราง → ทดลอง QR/Export ตามตาราง "ตรวจสอบหลัง Deploy" ใน [DEPLOYMENT.md](DEPLOYMENT.md)

---

## (ไม่บังคับ) ย้ายข้อมูลจากเครื่องขึ้น Supabase
ถ้าอยากเอาข้อมูลที่ทำไว้ในเครื่อง (SQLite) ขึ้นไปด้วย ให้ทำ **ก่อน** เข้าเว็บครั้งแรก (บน Windows ในโฟลเดอร์ `backend`)
```bat
.venv\Scripts\python.exe -m pip install -r requirements-prod.txt
.venv\Scripts\python.exe scripts\db_backup.py backup --out backups\move.json
set DATABASE_URL=<วาง URI ของ Supabase ตรงนี้ในหน้าต่าง cmd ของคุณเอง>
.venv\Scripts\python.exe scripts\db_backup.py restore backups\move.json --yes
set DATABASE_URL=
```
* ข้อมูลที่ย้ายรวมบัญชีผู้ใช้ด้วย ถ้าในเครื่องมีบัญชีที่ใช้รหัส **`admin999`** ต้อง **เปลี่ยนรหัสทันที** หลังขึ้นเว็บ (เมนูผู้ใช้ → เปลี่ยนรหัสผ่าน) เพราะรหัสนี้เดาง่ายมาก
* เมื่อมีบัญชีจากเครื่องแล้ว ไม่จำเป็นต้องตั้ง `INITIAL_ADMIN_*`

---

## Environment variables ทั้งหมด (สรุป)
| ที่ไหน | ชื่อ | จำเป็น | หมายเหตุ |
|---|---|---|---|
| Render | `DATABASE_URL` | ✔ | Supabase Session pooler (5432). ถ้าใช้ Transaction pooler (6543) ก็ได้ ระบบปิด prepared statements ให้เอง |
| Render | `JWT_SECRET` | ✔ | Render สุ่มให้ (≥ 32 ตัว) ห้ามเปลี่ยนบ่อย เปลี่ยนแล้วทุกคนต้องล็อกอินใหม่ |
| Render | `CORS_ORIGINS` | ✔ | ที่อยู่ Vercel ห้าม `*` |
| Render | `CORS_ORIGIN_REGEX` | – | ให้ลิงก์ Preview ของ Vercel ใช้ได้ |
| Render | `INITIAL_ADMIN_USERNAME`, `INITIAL_ADMIN_PASSWORD` | ครั้งแรก | สร้าง Admin เฉพาะตอนยังไม่มีบัญชีเลย ลบรหัสออกหลังเข้าได้ |
| Render | `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL` | – | AI Copilot แบบ OpenAI-compatible ไม่ใส่ = rule-based |
| Render | `ENVIRONMENT=production`, `SOLVER_NUM_WORKERS=2`, `SOLVER_TIME_LIMIT_SECONDS=60` | ตั้งให้แล้ว | |
| Vercel | `VITE_API_URL` | ✔ | ที่อยู่ Render ไม่มี `/` ท้าย แก้แล้วต้อง Redeploy |

## ข้อควรรู้ของแพ็กเกจฟรี
* **Render free** เครื่องหลับเมื่อไม่มีคนใช้ 15 นาที เปิดครั้งแรกรอ ~1 นาที (หน้าเว็บจะขึ้นข้อความให้รอแล้วลองใหม่) · CPU น้อย การจัดตารางช้ากว่าในเครื่องมาก · RAM 512 MB จึงตั้ง `SOLVER_NUM_WORKERS=2`
  ก่อนนำเสนอ/วันแข่ง ให้เปิด `/api/health` ปลุกเครื่องไว้ก่อน หรือใช้เครื่องตัวเอง (`start.bat`) เป็นแผนสำรอง
* **Supabase free** โปรเจกต์ถูกพักถ้าไม่มีการใช้งาน 7 วัน (กด Restore ใน Dashboard ได้) · ทำ Backup ก่อนวันสำคัญ (Supabase → Database → Backups หรือ `scripts/db_backup.py backup`)
* ไฟล์ `deploy/render-single-service.yaml` คือแบบเดิม (API + หน้าเว็บใน service เดียว + ฐานข้อมูลของ Render) เผื่ออยากใช้แทน

## แก้ปัญหาที่พบบ่อย
| อาการ | สาเหตุ / วิธีแก้ |
|---|---|
| หน้าเว็บขึ้น "เชื่อมต่อเซิร์ฟเวอร์ไม่ได้" | Render กำลังตื่น รอ 1 นาที · หรือ `VITE_API_URL` ผิด (แก้แล้ว Redeploy) · หรือ `CORS_ORIGINS` ไม่ตรงที่อยู่ Vercel (ดู Console ของเบราว์เซอร์ จะเห็นคำว่า CORS) |
| Render Logs: `Network is unreachable` / `could not translate host name` | ใช้ URI แบบ Direct connection อยู่ → เปลี่ยนเป็น **Session pooler** |
| Render Logs: `password authentication failed` | รหัสผ่านใน `DATABASE_URL` ผิด หรือยังมี `[ ]` ค้าง หรืออักขระพิเศษยังไม่แปลง |
| Render Logs: `ENVIRONMENT=production แต่การตั้งค่าไม่ปลอดภัย` | อ่านต่อท้ายข้อความ จะบอกว่าค่าไหนต้องแก้ (เช่น `JWT_SECRET` สั้นไป, `CORS_ORIGINS` เป็น `*`) |
| เข้าสู่ระบบไม่ได้ ครั้งแรก | ดู Render Logs ว่ามีบรรทัด "สร้าง Admin ... จาก INITIAL_ADMIN_*" ไหม ถ้าขึ้นว่ารหัสผ่านใช้ไม่ได้ ให้ตั้งรหัสที่ยาวและเดายากขึ้น แล้ว Save |
| Refresh หน้าแล้ว 404 บน Vercel | Root Directory ไม่ใช่ `frontend` (ไฟล์ `frontend/vercel.json` จึงไม่ถูกใช้) |
