# API Documentation — Next Class

> รายการนี้สร้างจาก route จริงของ FastAPI (`app.routes`) — เอกสารแบบโต้ตอบ: `http://<backend>/docs` (ปิดอัตโนมัติเมื่อ `ENVIRONMENT=production` เว้นแต่ตั้ง `ENABLE_DOCS=true`)

## การยืนยันตัวตน

* **Token mode (production)** — ตั้ง `ADMIN_TOKEN` และ `VIEWER_TOKEN` แล้วทุกคำขอต้องส่ง `Authorization: Bearer <token>`; token กำหนดบทบาท ผิด/ไม่มี → `401`
* **Dev mode (เครื่องพัฒนาเท่านั้น)** — ไม่ตั้ง token: บทบาทมาจาก header `X-Role: admin|viewer` (ไม่ส่ง = viewer) — ระบบไม่ยอมเริ่มในโหมดนี้ถ้า `ENVIRONMENT=production`
* `X-User` = ชื่อที่แสดงใน Audit Log (ไม่ใช่การยืนยันตัวตน)
* สิทธิ์ไม่พอ → `403` · ข้อมูลไม่ถูกต้อง → `422` · ไม่พบ → `404` · ลิงก์ QR ถูกเพิกถอน/หมดอายุ → `410` · ข้อผิดพลาดภายใน → `500` พร้อมรหัสอ้างอิง (ไม่มีรายละเอียดระบบ)

## Endpoints

| กลุ่ม | Method | Path | สิทธิ์ | คำอธิบาย |
|---|---|---|---|---|
| system | GET | `/api/health` | ไม่ต้องยืนยันตัวตน | Liveness + database check (used by hosting health checks). Returns 503 when the database is down. |
| datasets | GET | `/api/datasets` | Admin/Viewer | list_datasets |
| datasets | GET | `/api/datasets/{key}` | Admin/Viewer | list_rows |
| datasets | GET | `/api/datasets/{key}/template` | ไม่ต้องยืนยันตัวตน | template |
| datasets | GET | `/api/datasets/{key}/export` | Admin/Viewer | export |
| import & validation | POST | `/api/import/validate` | Admin/Viewer | Dry run: validate uploaded CSVs against stored data without saving anything. |
| import & validation | POST | `/api/import/commit` | Admin | Validate and save. Nothing is written if any error is found (all-or-nothing). |
| import & validation | POST | `/api/sample/load` | Admin | Replace all data with a bundled sample dataset (`challenge` = the Phase 3 Challenge-Ready dataset). |
| import & validation | GET | `/api/sample/files/{variant}/{key}` | ไม่ต้องยืนยันตัวตน | Download a bundled sample CSV (clean, or the deliberately broken demo copy). |
| import & validation | DELETE | `/api/data` | Admin | clear_data |
| import & validation | GET | `/api/validation` | Admin/Viewer | Run the Smart Data Validator on the data currently in the database. |
| import & validation | GET | `/api/import/history` | Admin/Viewer | history |
| dashboard | GET | `/api/dashboard` | Admin/Viewer | dashboard |
| scheduling | GET | `/api/schedules/config` | Admin/Viewer | Current solver configuration from environment (SOLVER_* variables). |
| scheduling | POST | `/api/schedules/precheck` | Admin/Viewer | Validate the dataset and run the feasibility pre-check without solving. |
| scheduling | POST | `/api/schedules/generate` | Admin | generate |
| scheduling | GET | `/api/schedules` | Admin/Viewer | list_runs |
| scheduling | GET | `/api/schedules/{run_id}/status` | Admin/Viewer | get_status |
| scheduling | GET | `/api/schedules/{run_id}` | Admin/Viewer | Full Schedule Result. `entries` is only filled for a schedule that passed independent validation. |
| scheduling | GET | `/api/schedules/{run_id}/entries` | Admin/Viewer | Timetable grid(s) for a validated schedule, by class, teacher or room. |
| scheduling | GET | `/api/schedules/{run_id}/scores` | Admin/Viewer | get_scores |
| scheduling | GET | `/api/schedules/{run_id}/validation` | Admin/Viewer | Stored independent-validation report; `recheck=true` re-validates against current data. |
| scheduling | GET | `/api/schedules/{run_id}/diagnostics` | Admin/Viewer | get_diagnostics |
| scheduling | DELETE | `/api/schedules/{run_id}` | Admin | delete_run |
| phase 3 | GET | `/api/auth/me` | Admin/Viewer | me |
| phase 3 | GET | `/api/constraints/registry` | Admin/Viewer | Hard / soft / dynamic constraint registry with parameter schemas. |
| phase 3 | GET | `/api/constraints/dynamic` | Admin/Viewer | list_dynamic |
| phase 3 | POST | `/api/constraints/validate` | Admin/Viewer | Dry run: parameter + entity validation and static conflict detection. Stores nothing. |
| phase 3 | POST | `/api/constraints/propose` | Admin | Create a draft proposal from structured constraints (nothing is applied; use preview then apply). |
| phase 3 | POST | `/api/copilot/chat` | Admin/Viewer | chat |
| phase 3 | GET | `/api/copilot/suggestions` | Admin/Viewer | suggestions |
| phase 3 | GET | `/api/copilot/status` | Admin/Viewer | API connection status. `probe=true` makes one tiny real call to Gemini (only when a key is configured). |
| phase 3 | GET | `/api/copilot/history` | Admin/Viewer | history |
| phase 3 | GET | `/api/proposals` | Admin/Viewer | list_proposals |
| phase 3 | GET | `/api/proposals/{pid}` | Admin/Viewer | get_proposal |
| phase 3 | POST | `/api/proposals/{pid}/preview` | Admin | Run the real solver + independent validator on the proposal in a separate preview run. Poll GET /proposals/{id}. |
| phase 3 | POST | `/api/proposals/{pid}/apply` | Admin | Admin confirmation: make the previewed timetable the new current version. |
| phase 3 | POST | `/api/proposals/{pid}/reject` | Admin | reject_proposal |
| phase 3 | GET | `/api/proposals/{pid}/entries` | Admin/Viewer | Before / after timetable grids for the preview (only once the proposal passed solver + validator). |
| phase 3 | GET | `/api/versions` | Admin/Viewer | versions |
| phase 3 | POST | `/api/versions/adopt` | Admin | adopt |
| phase 3 | POST | `/api/versions/undo` | Admin | undo_version |
| phase 3 | GET | `/api/audit` | Admin | audit_log |
| phase 3 | GET | `/api/simulation/scenarios` | Admin/Viewer | scenarios |
| phase 3 | POST | `/api/simulation/run` | Admin | Run scenarios in the background with the real solver. Results live only in memory; nothing is saved or applied. |
| phase 3 | GET | `/api/simulation/jobs/{jid}` | Admin/Viewer | sim_job |
| phase 3 | POST | `/api/simulation/propose` | Admin | Turn simulation scenarios into a normal draft proposal on the REAL dataset. Still needs preview + admin apply. |
| phase 4 | GET | `/api/overview` | Admin/Viewer | Dashboard data. Every number is counted from the database / current schedule. |
| phase 4 | GET | `/api/timetable` | Admin/Viewer | timetable |
| phase 4 | GET | `/api/analytics` | Admin/Viewer | analytics |
| phase 4 | GET | `/api/analytics/{section}` | Admin/Viewer | analytics_section |
| phase 4 | GET | `/api/history` | Admin/Viewer | history |
| phase 4 | GET | `/api/history/compare` | Admin/Viewer | Diff two versions: a = older/base, b = newer. |
| phase 4 | GET | `/api/history/{vid}` | Admin/Viewer | history_detail |
| phase 4 | POST | `/api/history/{vid}/restore` | Admin | Restore = create a NEW current version from the selected version's snapshot. Nothing is deleted. |
| phase 4 | GET | `/api/export/{fmt}` | Admin/Viewer | Export the schedule exactly as filtered in the UI (same filter parameters as /timetable). |
| phase 4 | GET | `/api/share` | Admin | list_links |
| phase 4 | POST | `/api/share` | Admin | create_link |
| phase 4 | POST | `/api/share/{sid}/revoke` | Admin | revoke_link |
| phase 4 | GET | `/api/public/{token}` | ไม่ต้องยืนยันตัวตน | Read-only timetable for a QR link. Only the link's scope is returned; no auth header is read or needed. |
| phase 4 | GET | `/api/public/{token}/export/{fmt}` | ไม่ต้องยืนยันตัวตน | public_export |

สิทธิ์ "Admin/Viewer" = ต้องยืนยันตัวตน และบาง endpoint ตรวจสิทธิ์ละเอียดภายใน (เช่น Export XLSX, Analytics ส่วนครู, การสั่งเปลี่ยนแปลงผ่าน AI) ตาม `VIEWER_EXPORT_FORMATS` / `VIEWER_ANALYTICS_SECTIONS`

## ตัวอย่าง

```bash
# สุขภาพระบบ (ใช้กับ health check ของ hosting)
curl https://<host>/api/health
# โหลดข้อมูลตัวอย่าง + สร้างตาราง (Admin)
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" https://<host>/api/sample/load
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{"time_limit_seconds":30}' https://<host>/api/schedules/generate
curl -H "Authorization: Bearer $ADMIN_TOKEN" https://<host>/api/schedules/<id>/status
# นำเข้า CSV (ตรวจอย่างเดียว / บันทึก)
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" -F files=@teachers.csv -F files=@subjects.csv https://<host>/api/import/validate
# AI Copilot
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{"message":"ห้ามครู T03 สอนวันพุธ"}' https://<host>/api/copilot/chat
```
