import en from "./i18n-en";

/** Lightweight UI translation (Thai → English).
 *  The source code keeps its Thai text; when English is selected, a MutationObserver swaps visible
 *  text nodes and a few attributes (placeholder, title, aria-label, alt) for their dictionary entry.
 *  Real data (teacher names, subjects, rooms...) is never in the dictionary, so it stays as is.
 *  Mark any element with data-no-i18n to leave its whole subtree untouched. */
export type Lang = "th" | "en";
const KEY = "nextclass.lang";
const THAI = /[฀-๿]/;
const ATTRS = ["placeholder", "title", "aria-label", "alt"] as const;

const norm = (s: string) => s.replace(/\s+/g, " ").trim();
const exact = new Map<string, string>(Object.entries(en).map(([k, v]) => [norm(k), v]));

/** Templates such as "{0} คาบ" become anchored regexes. A placeholder glued directly to Thai letters
 *  (e.g. "เลือก{0}") only accepts a value that itself translates, so Thai names are never half-translated. */
interface Pattern { re: RegExp; en: string; glued: Set<number>; weight: number }
const patterns: Pattern[] = [];
for (const [th, eng] of exact) {
  // Skip templates with two placeholders side by side ("{0}{1}"): the split point is ambiguous.
  // Such text usually joins pieces with " · ", which the piece-by-piece fallback below handles.
  if (!/\{\d+\}/.test(th) || /\}\{/.test(th)) continue;
  const glued = new Set<number>();
  let src = "";
  const parts = th.split(/(\{\d+\})/);
  parts.forEach((p, i) => {
    const m = /^\{(\d+)\}$/.exec(p);
    if (!m) { src += p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); return; }
    const before = parts[i - 1] ?? "", after = parts[i + 1] ?? "";
    if (THAI.test(before.slice(-1)) || THAI.test(after.slice(0, 1))) glued.add(Number(m[1]));
    src += "(.+?)";
  });
  patterns.push({ re: new RegExp(`^${src}$`), en: eng, glued, weight: th.replace(/\{\d+\}/g, "").length });
}
patterns.sort((a, b) => b.weight - a.weight);

function viaPattern(n: string, depth = 0): string | null {
  if (depth > 2) return null;
  for (const p of patterns) {
    const m = p.re.exec(n);
    if (!m) continue;
    let ok = true;
    const out = p.en.replace(/\{(\d+)\}/g, (_, i) => {
      const v = m[Number(i) + 1] ?? "";
      const t = THAI.test(v) ? translateAt(v, depth + 1) : null;
      if (t != null) return t;
      if (p.glued.has(Number(i)) && THAI.test(v)) ok = false;
      return v;
    });
    if (ok) return out;
  }
  return null;
}

function lookup(n: string, depth = 0): string | null {
  const hit = exact.get(n) ?? viaPattern(n, depth);
  if (hit != null) return hit;
  // "a · b · c" built from separate pieces: translate each piece on its own
  if (n.includes(" · ")) {
    const parts = n.split(" · ");
    const tr = parts.map((p) => (THAI.test(p) ? exact.get(norm(p)) ?? viaPattern(norm(p), depth + 1) ?? p : p));
    if (tr.some((t, i) => t !== parts[i])) return tr.join(" · ");
  }
  return null;
}

/** Translate one string to English (keeps leading/trailing whitespace). Returns null when unknown. */
export function translate(s: string): string | null {
  return translateAt(s, 0);
}
function translateAt(s: string, depth: number): string | null {
  const n = norm(s);
  if (!n || !THAI.test(n)) return null;
  const t = lookup(n, depth);
  if (t == null) return null;
  return (s.match(/^\s*/)?.[0] ?? "") + t + (s.match(/\s*$/)?.[0] ?? "");
}

function readLang(): Lang {
  try { return localStorage.getItem(KEY) === "en" ? "en" : "th"; } catch { return "th"; }
}
let lang: Lang = readLang();
export const getLang = () => lang;
/** For Intl APIs (dates, numbers). */
export const locale = () => (lang === "en" ? "en-GB" : "th-TH");
/** Inline choice for code that builds text itself (e.g. download file names, confirm()). */
export const tr = (th: string) => (lang === "en" ? translate(th) ?? th : th);

const textMemo = new WeakMap<Text, { th: string; en: string }>();
const attrMemo = new WeakMap<Element, Record<string, { th: string; en: string }>>();

function skip(el: Element | null): boolean {
  for (let e = el; e; e = e.parentElement) {
    const tag = e.tagName;
    if (tag === "SCRIPT" || tag === "STYLE" || tag === "TEXTAREA" || tag === "CODE" || tag === "PRE") return true;
    if (e.hasAttribute("data-no-i18n") || (e as HTMLElement).isContentEditable) return true;
  }
  return false;
}

function doText(node: Text) {
  const v = node.nodeValue ?? "";
  const memo = textMemo.get(node);
  if (lang === "th") { if (memo && v === memo.en) node.nodeValue = memo.th; return; }
  if (memo && v === memo.en) return;
  if (!THAI.test(v) || skip(node.parentElement)) return;
  const t = translate(v);
  if (t != null && t !== v) { textMemo.set(node, { th: v, en: t }); node.nodeValue = t; }
}

function doAttrs(el: Element) {
  let memo = attrMemo.get(el);
  if (lang === "en" && skip(el)) return;
  for (const a of ATTRS) {
    const v = el.getAttribute(a);
    if (v == null) continue;
    const m = memo?.[a];
    if (lang === "th") { if (m && v === m.en) el.setAttribute(a, m.th); continue; }
    if (m && v === m.en) continue;
    if (!THAI.test(v)) continue;
    const t = translate(v);
    if (t != null && t !== v) {
      if (!memo) { memo = {}; attrMemo.set(el, memo); }
      memo[a] = { th: v, en: t };
      el.setAttribute(a, t);
    }
  }
}

function walk(root: Node) {
  if (root.nodeType === Node.TEXT_NODE) { doText(root as Text); return; }
  if (root.nodeType !== Node.ELEMENT_NODE) return;
  const el = root as Element;
  if (skip(el)) return;
  doAttrs(el);
  const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    if (n.nodeType === Node.TEXT_NODE) doText(n as Text);
    else doAttrs(n as Element);
  }
}

let originalTitle = "";
function applyDocument() {
  document.documentElement.lang = lang;
  if (!originalTitle) originalTitle = document.title;
  document.title = lang === "en" ? translate(originalTitle) ?? originalTitle : originalTitle;
  walk(document.body);
}

const listeners = new Set<() => void>();
export function subscribeLang(fn: () => void) { listeners.add(fn); return () => { listeners.delete(fn); }; }

export function setLang(l: Lang) {
  lang = l;
  try { localStorage.setItem(KEY, l); } catch { /* private mode: keep for this visit only */ }
  applyDocument();
  listeners.forEach((f) => f());
}

/** Start watching the page. Call once before the app renders. */
export function startI18n() {
  const obs = new MutationObserver((list) => {
    if (lang === "th") return;
    for (const m of list) {
      if (m.type === "characterData") doText(m.target as Text);
      else if (m.type === "attributes") doAttrs(m.target as Element);
      else m.addedNodes.forEach(walk);
    }
  });
  obs.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: [...ATTRS] });
  applyDocument();
}
