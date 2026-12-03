// Phase 5 browser check against a PRODUCTION (single-service, token mode) server.
// Env: NEXT_CLASS_URL (default http://127.0.0.1:8100), ADMIN_TOKEN, VIEWER_TOKEN, SHARE_TOKEN (optional), SHOTS_DIR
// Run: node e2e/phase5-prod-ui.cjs   (needs the `playwright` package)
const { chromium } = require('playwright');
const fs = require('fs');
const B = process.env.NEXT_CLASS_URL || 'http://127.0.0.1:8100';
const OUT = process.env.SHOTS_DIR || 'e2e-shots/phase5'; fs.mkdirSync(OUT, { recursive: true });
const results = [];
const check = (name, ok, detail = '') => { results.push({ name, ok, detail }); console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name} ${detail}`); };

(async () => {
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  const errors = [];
  async function page(w, h, auth) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    if (auth) await ctx.addInitScript((a) => localStorage.setItem('nextclass.auth', JSON.stringify(a)), auth);
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push(`[${w}] pageerror ${e.message}`));
    return p;
  }
  const overflow = (p) => p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  const shot = async (p, n) => { await p.waitForTimeout(1200); await p.screenshot({ path: `${OUT}/${n}.png` }); };
  const admin = { role: 'admin', user: 'admin', token: process.env.ADMIN_TOKEN };
  const viewer = { role: 'viewer', user: 'viewer', token: process.env.VIEWER_TOKEN };

  // 1. no token -> not signed in, nothing leaks
  let p = await page(1440, 900, null);
  await p.goto(B + '/'); await p.waitForTimeout(2000);
  check('no token: shows "ไม่ได้เข้าสู่ระบบ"', await p.locator('text=ไม่ได้เข้าสู่ระบบ').count() > 0);
  await shot(p, 'p-no-token');

  // 2. admin: deep link + refresh on every route (SPA fallback from FastAPI)
  p = await page(1440, 900, admin);
  for (const r of ['/', '/timetable', '/analytics', '/history', '/share', '/copilot', '/import', '/data', '/validator']) {
    const resp = await p.goto(B + r); await p.waitForTimeout(800);
    await p.reload(); await p.waitForTimeout(800);
    const ok = resp.status() === 200 && (await p.locator('#root *').count()) > 5;
    check(`admin route ${r} loads + refresh`, ok, `status=${resp.status()} overflow=${await overflow(p)}`);
  }
  check('admin badge shown', await p.locator('button:has-text("Admin")').count() > 0);
  await p.goto(B + '/timetable'); await shot(p, 'p-admin-timetable');

  // 3. viewer: restricted UI
  p = await page(1440, 900, viewer);
  await p.goto(B + '/history'); await p.waitForTimeout(1500);
  check('viewer badge shown', await p.locator('button:has-text("Viewer")').count() > 0);
  await shot(p, 'p-viewer-history');

  // 4. responsive: mobile + tablet, no page-level horizontal overflow
  for (const [w, h, n] of [[390, 844, 'mobile'], [834, 1112, 'tablet']]) {
    p = await page(w, h, admin);
    for (const r of ['/', '/timetable', '/analytics']) {
      await p.goto(B + r); await p.waitForTimeout(1200);
      const o = await overflow(p);
      check(`${n} ${r} no horizontal overflow`, o <= 1, `overflow=${o}px`);
    }
    await shot(p, `p-${n}-analytics`);
  }

  // 5. public QR viewer without login (another "device")
  if (process.env.SHARE_TOKEN) {
    p = await page(390, 844, null);
    const resp = await p.goto(`${B}/v/${process.env.SHARE_TOKEN}`); await p.waitForTimeout(2000);
    check('public QR page opens without login', resp.status() === 200 && (await p.locator('#root *').count()) > 5);
    await shot(p, 'p-public-mobile');
  }
  check('no JavaScript page errors', errors.length === 0, errors.slice(0, 3).join(' | '));
  await browser.close();
  const ok = results.filter((r) => r.ok).length;
  console.log(`\n${ok}/${results.length} UI checks passed`);
  fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 1));
  process.exit(ok === results.length ? 0 : 1);
})();
