import { CheckCircle2, Megaphone, PlusCircle, Server, ShieldCheck, Sparkles, Wrench, type LucideIcon } from "lucide-react";
import { Fragment, useEffect, useSyncExternalStore, type ReactNode } from "react";
import { Card, PageHeader } from "../components/ui";
import { CURRENT_VERSION, KIND_LABEL, RELEASES, markChangelogSeen, visibleChanges, type ChangeKind } from "../lib/changelog";
import { getLang, locale, subscribeLang } from "../lib/i18n";
import { cn } from "../lib/meta";

const KIND_STYLE: Record<ChangeKind, { icon: LucideIcon; tone: string }> = {
  new: { icon: PlusCircle, tone: "text-sage-700 bg-sage-50 border-sage-100" },
  improved: { icon: Sparkles, tone: "text-sky-700 bg-sky-50 border-sky-100" },
  fixed: { icon: Wrench, tone: "text-amber-700 bg-amber-50 border-amber-100" },
  security: { icon: ShieldCheck, tone: "text-rose-700 bg-rose-50 border-rose-100" },
  server: { icon: Server, tone: "text-ink-600 bg-ink-50 border-ink-100" },
};

/** **bold** and `code` only — the update log is our own text, never user input. */
function Rich({ text }: { text: string }): ReactNode {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={i} className="font-semibold text-ink-900">{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={i} className="rounded bg-ink-50 px-1 py-0.5 text-[12px] text-ink-700">{part.slice(1, -1)}</code>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

/** "Log อัปเดต": what changed in each version. Open to every role; admin-only items are hidden from teachers / students. */
export default function ChangelogPage({ staff }: { staff: boolean }) {
  const lang = useSyncExternalStore(subscribeLang, getLang);
  const t = (x: { th: string; en: string }) => (lang === "en" ? x.en : x.th);
  useEffect(() => { markChangelogSeen(); }, []);
  const fmt = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric" });
  return (
    <>
      <PageHeader title="Log อัปเดต" subtitle={`เวอร์ชันปัจจุบัน ${CURRENT_VERSION} · มีอะไรใหม่ในแต่ละเวอร์ชัน`} />
      <div className="mx-auto max-w-4xl space-y-6" data-no-i18n>
        {RELEASES.map((r, ri) => (
          <Card key={r.version} className="p-5 sm:p-6" data-release={r.version}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-sage-600 px-3 py-1 text-sm font-bold text-white">
                <Megaphone size={14} /> v{r.version}
              </span>
              {ri === 0 && <span className="chip bg-sage-100 text-sage-800">{lang === "en" ? "Latest" : "ล่าสุด"}</span>}
              <span className="text-sm text-ink-400">{fmt(r.date)}</span>
            </div>
            <h2 className="mt-3 text-lg font-bold text-ink-900">{t(r.title)}</h2>
            <div className="mt-4 space-y-4">
              {visibleChanges(r, staff).map(([kind, items]) => {
                const { icon: Icon, tone } = KIND_STYLE[kind];
                return (
                  <section key={kind}>
                    <h3 className={cn("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold", tone)}>
                      <Icon size={13} /> {t(KIND_LABEL[kind])}
                    </h3>
                    <ul className="mt-2 space-y-1.5">
                      {items.map((it, i) => (
                        <li key={i} className="flex gap-2 text-sm leading-relaxed text-ink-600">
                          <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-ink-300" />
                          <span><Rich text={t(it)} /></span>
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}
