/* Writes ../CHANGELOG.md from src/lib/changelog.ts (the in-app "Log อัปเดต" page uses the same data).
 * Run from the frontend folder:  npm run changelog
 * The Markdown is for everyone reading the repository, so it lists every item (admin-only ones included). */
const ts = require("typescript");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "../src/lib/changelog.ts"), "utf8");
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = { exports: {} };
// the data module only imports React for its hook; a stub is enough here
new Function("module", "exports", "require", js)(mod, mod.exports, (name) => (name === "react" ? { useSyncExternalStore: () => undefined } : require(name)));
const { RELEASES, KIND_ORDER, KIND_LABEL } = mod.exports;

const TH_MONTH = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"];
const thDate = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${d} ${TH_MONTH[m - 1]} ${y + 543}`; };

const out = ["# บันทึกการอัปเดต — Next Class", "",
  "> ไฟล์นี้สร้างจาก `frontend/src/lib/changelog.ts` ด้วย `npm run changelog` — แก้ที่ไฟล์นั้นแล้วสร้างใหม่ (เนื้อหาเดียวกับหน้า **Log อัปเดต** ในเว็บ)", ""];
for (const r of RELEASES) {
  out.push(`## เวอร์ชัน ${r.version} — ${thDate(r.date)}`, "", `**${r.title.th}**`, "");
  for (const k of KIND_ORDER) {
    const items = r.changes[k] || [];
    if (!items.length) continue;
    out.push(`### ${KIND_LABEL[k].th}`);
    for (const it of items) out.push(`- ${it.th}${it.admin ? " _(ผู้ดูแลระบบ)_" : ""}`);
    out.push("");
  }
}
fs.writeFileSync(path.join(__dirname, "../../CHANGELOG.md"), out.join("\n"), "utf8");
console.log(`CHANGELOG.md written (${RELEASES.length} releases, latest ${RELEASES[0].version})`);
