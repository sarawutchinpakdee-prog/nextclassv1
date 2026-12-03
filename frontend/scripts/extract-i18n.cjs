/* Lists Thai UI text in src/ that has no English entry in src/lib/i18n-en.ts.
 * Run from the frontend folder:  node scripts/extract-i18n.cjs
 * Then add the printed keys (with their English) to src/lib/i18n-en.ts. */
const ts = require("typescript");
const fs = require("fs");
const path = require("path");

const TH = /[฀-๿]/;
const found = new Map();
const add = (k, f) => {
  k = k.replace(/\s+/g, " ").trim();
  if (TH.test(k) && !found.has(k)) found.set(k, f);
};
function scan(p) {
  const sf = ts.createSourceFile(p, fs.readFileSync(p, "utf8"), ts.ScriptTarget.Latest, true, p.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  (function visit(n) {
    if (ts.isJsxText(n)) add(n.text, p);
    else if ((ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) && !ts.isImportDeclaration(n.parent)) add(n.text, p);
    else if (ts.isTemplateExpression(n)) {
      let s = n.head.text;
      n.templateSpans.forEach((sp, i) => { s += `{${i}}` + sp.literal.text; });
      add(s, p);
    }
    ts.forEachChild(n, visit);
  })(sf);
}
function walk(d) {
  for (const f of fs.readdirSync(d)) {
    const p = path.join(d, f);
    if (fs.statSync(p).isDirectory()) walk(p);
    // changelog.ts carries its own English text for every entry
    else if (/\.tsx?$/.test(f) && !/i18n-en\.ts$/.test(f) && !/changelog\.ts$/.test(f)) scan(p);
  }
}
walk("src");
const dict = fs.readFileSync("src/lib/i18n-en.ts", "utf8");
const have = new Set([...dict.matchAll(/^\s+("(?:[^"\\]|\\.)*"):/gm)].map((m) => JSON.parse(m[1]).replace(/\s+/g, " ").trim()));
const missing = [...found].filter(([k]) => !have.has(k));
for (const [k, f] of missing) console.log(`${JSON.stringify(k)}  // ${f}`);
console.log(`\n${missing.length} of ${found.size} Thai strings have no English entry (some are data/regex, not UI text).`);
