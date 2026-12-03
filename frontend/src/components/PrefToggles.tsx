import { Languages, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";
import { getLang, setLang, subscribeLang } from "../lib/i18n";
import { cn } from "../lib/meta";
import { getTheme, setTheme, subscribeTheme } from "../lib/theme";

/** Language (ไทย / English) and light / dark switches. `floating` pins them to the top-right corner
 *  for pages without the app header (sign-in, public QR viewer). */
export default function PrefToggles({ floating = false }: { floating?: boolean }) {
  const lang = useSyncExternalStore(subscribeLang, getLang);
  const theme = useSyncExternalStore(subscribeTheme, getTheme);
  const pill = "flex h-8 items-center gap-1.5 rounded-full border border-sage-100 bg-white/70 px-2.5 text-xs font-semibold text-ink-700 transition hover:bg-white hover:border-sage-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-sage-400";
  return (
    <div className={cn("flex items-center gap-1.5 print:hidden", floating && "fixed right-4 top-4 z-50")} data-no-i18n>
      <button type="button" className={pill} onClick={() => setLang(lang === "th" ? "en" : "th")}
        aria-label={lang === "th" ? "Switch to English" : "สลับเป็นภาษาไทย"} title={lang === "th" ? "Switch to English" : "สลับเป็นภาษาไทย"}>
        <Languages size={14} className="hidden sm:block" />
        <span className={cn(lang === "th" ? "text-sage-700" : "text-ink-400 hidden sm:inline")}>TH</span>
        <span className="hidden text-ink-300 sm:inline">/</span>
        <span className={cn(lang === "en" ? "text-sage-700" : "text-ink-400 hidden sm:inline")}>EN</span>
      </button>
      <button type="button" className={cn(pill, "w-8 justify-center px-0")} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
        aria-label={theme === "dark" ? (lang === "en" ? "Switch to light mode" : "เปลี่ยนเป็นโหมดสว่าง") : (lang === "en" ? "Switch to dark mode" : "เปลี่ยนเป็นโหมดมืด")}
        title={theme === "dark" ? (lang === "en" ? "Light mode" : "โหมดสว่าง") : (lang === "en" ? "Dark mode" : "โหมดมืด")}>
        {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
      </button>
    </div>
  );
}
