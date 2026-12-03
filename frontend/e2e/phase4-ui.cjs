// Phase 4 browser check (Playwright). Needs: backend + frontend running, sample data loaded and one adopted version.
// Run: NODE_PATH=$(npm root -g) node e2e/phase4-ui.cjs  (or npm i -D playwright first)
const { chromium } = require('playwright');
const fs = require('fs');
const OUT = process.env.SHOTS_DIR || 'e2e-shots'; fs.mkdirSync(OUT, { recursive: true });
const B = process.env.NEXT_CLASS_URL || 'http://localhost:5173';
const log = (...a) => console.log(...a);
(async () => {
  const browser = await chromium.launch();
  const errors = [];
  async function page(w, h, role = 'admin') {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, acceptDownloads: true });
    await ctx.addInitScript((r) => localStorage.setItem('nextclass.auth', JSON.stringify({ role: r, user: r, token: '' })), role);
    const p = await ctx.newPage();
    p.on('console', (m) => { if (m.type() === 'error') errors.push(`[${w}] ${m.text()}`); });
    p.on('pageerror', (e) => errors.push(`[${w}] pageerror ${e.message}`));
    return p;
  }
  const overflow = async (p) => p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  const shot = async (p, n) => { await p.waitForTimeout(900); await p.screenshot({ path: `${OUT}/${n}.png`, fullPage: false }); };

  // ---------------- desktop admin
  let p = await page(1440, 900);
  await p.goto(B + '/'); await p.waitForSelector('text=ภาพรวม Next Class'); await shot(p, 'd-dashboard');
  log('dash kpi groups', await p.locator('text=กลุ่มเรียน').first().isVisible());
  await p.goto(B + '/timetable'); await p.waitForSelector('table[aria-label="ตารางเรียนรายสัปดาห์"]'); await shot(p, 'd-timetable-week');
  const chips = p.locator('table[aria-label="ตารางเรียนรายสัปดาห์"] button[aria-pressed]');
  log('week chips', await chips.count());
  await chips.first().click(); await p.waitForTimeout(300);
  const dimmed = await p.locator('button.opacity-25').count(); const total = await chips.count();
  log('highlight dimmed', dimmed, 'of', total, 'status:', (await p.locator('[role=status]').first().innerText()).replace(/\n/g, ' | '));
  await shot(p, 'd-timetable-highlight');
  await p.getByRole('tab', { name: 'ครู' }).last().click(); await p.waitForTimeout(300);
  log('teacher mode dimmed', await p.locator('button.opacity-25').count());
  await p.getByRole('tab', { name: 'ทั้งหมด' }).last().click();
  await chips.first().dblclick(); await p.waitForSelector('[role=dialog]'); await shot(p, 'd-detail'); await p.keyboard.press('Escape');
  // filters
  await p.getByRole('button', { name: /^กลุ่มเรียน/ }).first().click();
  await p.locator('[role=checkbox]').first().click(); await p.locator('[role=checkbox]').nth(1).click();
  await p.keyboard.press('Escape'); await p.mouse.click(10, 10);
  await p.getByRole('button', { name: /^วัน/ }).first().click(); await p.locator('[role=checkbox]').first().click(); await p.mouse.click(10, 10);
  await p.waitForTimeout(400);
  log('url after filters', p.url());
  log('footer', await p.locator('text=/แสดง \\d+ จาก \\d+ คาบ/').innerText());
  await shot(p, 'd-timetable-filtered');
  // export with filter (csv + xlsx + pdf)
  await p.getByRole('button', { name: 'Export' }).click();
  for (const f of ['CSV', 'XLSX', 'PDF']) {
    const [dl] = await Promise.all([p.waitForEvent('download'), p.locator('[role=dialog] button', { hasText: f }).first().click()]);
    const path = `${OUT}/export-full.${f.toLowerCase()}`; await dl.saveAs(path); log('download', f, dl.suggestedFilename(), fs.statSync(path).size);
    await p.getByRole('button', { name: 'Export' }).click().catch(() => {});
  }
  await p.keyboard.press('Escape');
  // search + empty
  await p.goto(B + '/timetable?q=zzzzzz'); await p.waitForSelector('text=ไม่พบคาบเรียนที่ตรงกับตัวกรอง'); log('empty state ok'); await shot(p, 'd-empty');
  // day + list views
  await p.goto(B + '/timetable'); await p.getByRole('tab', { name: 'รายวัน' }).click(); await shot(p, 'd-day');
  await p.getByRole('tab', { name: 'รายการ' }).click(); await p.getByRole('button', { name: 'เรียงตามครู' }).click(); await shot(p, 'd-list');
  // analytics
  await p.goto(B + '/analytics'); await p.waitForSelector('text=Hard Constraint Status'); await shot(p, 'd-analytics-quality');
  for (const t of ['กลุ่มเรียน', 'ครู', 'ห้อง']) { await p.getByRole('tab', { name: t }).first().click(); await shot(p, `d-analytics-${t}`); }
  // history: generate new run via UI, adopt, compare, restore, undo
  // the generate button now lives under the data check (step 2)
  await p.goto(B + '/validator'); await p.getByRole('button', { name: 'สร้างตาราง' }).waitFor();
  await p.locator('select').first().selectOption('30');
  await p.getByRole('button', { name: 'สร้างตาราง' }).click();
  await p.locator('[role=dialog]').getByRole('button', { name: 'สร้างตาราง' }).click().catch(() => undefined);
  await p.goto(B + '/history'); await p.waitForSelector('text=รายการเวอร์ชัน');
  await p.getByRole('button', { name: 'ใช้เป็นตารางปัจจุบัน' }).first().waitFor({ timeout: 90000 });
  await p.getByRole('button', { name: 'ใช้เป็นตารางปัจจุบัน' }).first().click(); await p.getByRole('button', { name: 'ยืนยัน', exact: true }).click();
  await p.waitForSelector('text=เวอร์ชัน 2'); log('v2 adopted via UI');
  await p.getByRole('button', { name: 'เปรียบเทียบ' }).nth(0).click(); await p.getByRole('button', { name: 'เปรียบเทียบ' }).nth(0).click();
  await p.waitForSelector('text=คาบที่เปลี่ยน'); log('compare:', (await p.locator('text=คาบที่เปลี่ยน').locator('..').innerText()).replace(/\n/g, ' '));
  await shot(p, 'd-history-compare');
  await p.getByRole('button', { name: 'Restore' }).first().click(); await p.waitForSelector('text=ยืนยัน Restore'); await shot(p, 'd-restore-confirm');
  await p.getByRole('button', { name: 'ยืนยัน Restore' }).click(); await p.waitForSelector('text=Restore สำเร็จ'); log('restore ok');
  await p.getByRole('button', { name: 'Undo ล่าสุด' }).click(); await p.getByRole('button', { name: 'ยืนยัน Undo' }).click(); await p.waitForSelector('text=Undo สำเร็จ'); log('undo ok');
  log('versions now', await p.locator('li >> text=/^เวอร์ชัน \\d+$/').count());
  await shot(p, 'd-history');
  // share/QR
  await p.goto(B + '/share'); await p.locator('select').first().selectOption({ index: 1 });
  await p.getByRole('button', { name: 'สร้าง QR Code' }).click(); await p.waitForSelector('img[data-qr]'); await shot(p, 'd-qr');
  const url = await p.locator('img[data-qr]').getAttribute('data-qr'); log('qr url', url);
  await p.locator('img[data-qr]').screenshot({ path: `${OUT}/qr.png` });
  await p.keyboard.press('Escape');
  // public viewer on mobile
  let m = await page(390, 844, 'viewer');
  await m.goto(url); await m.waitForSelector('text=อ่านอย่างเดียว'); await shot(m, 'm-public'); log('public overflow', await overflow(m));
  // revoke and reload public
  await p.getByRole('button', { name: 'Revoke' }).first().click(); await p.getByRole('button', { name: 'Revoke' }).last().click(); await p.waitForSelector('text=ยกเลิกลิงก์แล้ว');
  await m.reload(); await m.waitForSelector('text=ลิงก์นี้ใช้ไม่ได้แล้ว'); log('revoked public blocked'); await shot(m, 'm-public-revoked');

  // ---------------- viewer desktop
  let v = await page(1280, 860, 'viewer');
  await v.goto(B + '/share'); await v.waitForSelector('text=เฉพาะ Admin เท่านั้น'); log('viewer share locked');
  await v.goto(B + '/history'); await v.waitForSelector('text=รายการเวอร์ชัน'); log('viewer restore buttons', await v.getByRole('button', { name: 'Restore' }).count(), 'generate', await v.getByRole('button', { name: 'สร้างตาราง' }).count());
  await v.goto(B + '/analytics'); await v.getByRole('tab', { name: /ครู/ }).click(); await v.waitForSelector('text=ไม่มีสิทธิ์ดู Analytics ส่วนนี้'); log('viewer teacher analytics locked');
  await v.goto(B + '/timetable'); await v.getByRole('button', { name: 'Export' }).click(); log('viewer xlsx disabled', await v.locator('[role=dialog] button', { hasText: 'XLSX' }).first().isDisabled());
  await shot(v, 'v-export');
  log('viewer nav has import', await v.locator('nav >> text=นำเข้าข้อมูล').count());
  await v.goto(B + '/'); await shot(v, 'v-dashboard');

  // ---------------- responsive sweep
  for (const [n, w, h] of [['tablet', 834, 1112], ['tabletL', 1180, 820], ['mobile', 390, 844]]) {
    const q = await page(w, h);
    for (const path of ['/', '/timetable', '/analytics', '/history', '/share']) {
      await q.goto(B + path); await q.waitForLoadState('networkidle'); await q.waitForTimeout(700);
      const o = await overflow(q); log(`${n} ${path} overflow=${o}`);
      await q.screenshot({ path: `${OUT}/${n}${path.replace(/\//g, '_') || '_root'}.png` });
    }
    if (n === 'mobile') {
      await q.goto(B + '/timetable'); await q.getByRole('button', { name: /ตัวกรอง/ }).click(); await q.waitForSelector('[role=dialog][aria-label=ตัวกรอง]'); await shot(q, 'm-filter-drawer');
      await q.locator('[role=dialog] [role=checkbox]').first().click(); await q.getByRole('button', { name: /^ดู \d+ คาบ/ }).click(); await shot(q, 'm-timetable-filtered');
      await q.getByRole('button', { name: 'เมนูเพิ่มเติม' }).click(); await shot(q, 'm-more');
    }
  }
  log('CONSOLE ERRORS', errors.length, errors.slice(0, 10));
  await browser.close();
})().catch((e) => { console.error('FAIL', e); process.exit(1); });
