/** Light / dark mode. Default follows the operating system; a choice made with the toggle is remembered. */
export type Theme = "light" | "dark";
const KEY = "nextclass.theme";
const media = typeof window !== "undefined" ? window.matchMedia("(prefers-color-scheme: dark)") : null;

function stored(): Theme | null {
  try { const v = localStorage.getItem(KEY); return v === "dark" || v === "light" ? v : null; } catch { return null; }
}
export const getTheme = (): Theme => stored() ?? (media?.matches ? "dark" : "light");

const listeners = new Set<() => void>();
export function subscribeTheme(fn: () => void) { listeners.add(fn); return () => { listeners.delete(fn); }; }

function apply(t: Theme) {
  const root = document.documentElement;
  root.classList.toggle("dark", t === "dark");
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", t === "dark" ? "#111713" : "#fafaf7");
  listeners.forEach((f) => f());
}

export function setTheme(t: Theme) {
  try { localStorage.setItem(KEY, t); } catch { /* ignore */ }
  apply(t);
}

export function startTheme() {
  apply(getTheme());
  media?.addEventListener("change", () => { if (!stored()) apply(getTheme()); });
  // Always print on white paper
  window.addEventListener("beforeprint", () => document.documentElement.classList.remove("dark"));
  window.addEventListener("afterprint", () => apply(getTheme()));
}
