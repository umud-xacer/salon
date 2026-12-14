// Sodda hisob (sql/092): nechta mijoz keldi, qanchadan olindi, qancha chegirma va bonus, kimda qarz qoldi.
// Kassa va Hisobotlar bir xil ko'rinish va bir xil formuladan foydalanadi: narx − chegirma − bonus = olindi + qarz.
import { useState, type ReactNode } from "react";

import type { LedgerTotals, LedgerVisit } from "../../api/types";
import { formatDate, formatMoney, formatTime, METHOD_LABELS } from "../../components/format";
import { Badge, Button, Card, Empty, inputClass } from "../../components/ui";
import { useVocab } from "../vocab";

import { pickList, t } from "../../i18n";

function Figure({ label, value, sub, tone = "" }: { label: string; value: string; sub?: ReactNode; tone?: string }) {
  return (
    <div className="min-w-0 rounded-lg bg-page px-3 py-2.5">
      <p className="text-xs text-muted">{label}</p>
      <p className={`mt-0.5 text-lg font-semibold tabular-nums [overflow-wrap:anywhere] ${tone || "text-navy"}`}>{value}</p>
      {sub && <p className="text-xs text-muted">{sub}</p>}
    </div>
  );
}

export function LedgerSummary({ totals: g, title, hint }: { totals: LedgerTotals; title: string; hint?: string }) {
  return (
    <Card>
      <h2 className="text-sm font-medium">{title}</h2>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
        <Figure label={t("Keldi")} value={t("{a} kishi", { a: g.visits })}
          sub={g.walk_ins > 0 ? t("ko'chadan: {a}", { a: g.walk_ins }) : undefined} />
        <Figure label={t("Olindi")} value={formatMoney(g.paid)} tone="text-success" />
        <Figure label={t("Chegirma")} value={formatMoney(g.discount)} />
        <Figure label={t("Bonus")} value={formatMoney(g.bonus)} />
        <Figure label={t("Qarz")} value={formatMoney(g.due)} tone={g.due > 0 ? "text-danger" : ""}
          sub={g.debtors > 0 ? t("{a} kishidan", { a: g.debtors }) : undefined} />
      </div>
      {g.visits > 0 && (
        <p className="mt-3 text-xs leading-5 tabular-nums text-muted">
          {t("Xizmatlar narxi {a}", { a: formatMoney(g.price) })}
          {g.discount > 0 && <> − {t("chegirma {a}", { a: formatMoney(g.discount) })}</>}
          {g.bonus > 0 && <> − {t("bonus {a}", { a: formatMoney(g.bonus) })}</>}
          {g.due > 0 && <> − {t("qarz {a}", { a: formatMoney(g.due) })}</>}
          {" = "}<span className="font-medium text-ink">{t("olindi {a}", { a: formatMoney(g.paid) })}</span>
        </p>
      )}
    </Card>
  );
}

type Filter = "all" | "walk_in" | "debt" | "discount";
const PAGE = 50;
const dash = (n: number) => (n > 0 ? formatMoney(n) : "—");

/** Har mijoz — bitta qator. Bosilsa to'lov oynasi ochiladi. */
export function VisitList({ visits, withDate, onOpen }: {
  visits: LedgerVisit[];
  withDate: boolean;                 // bir necha kunlik davrda sana ham ko'rinadi
  onOpen: (visit: LedgerVisit) => void;
}) {
  const v = useVocab();
  const [filter, setFilter] = useState<Filter>("all");
  const [q, setQ] = useState("");
  const [shown, setShown] = useState(PAGE);

  const match: Record<Filter, (x: LedgerVisit) => boolean> = {
    all: () => true,
    walk_in: (x) => x.source === "walk_in",
    debt: (x) => x.due > 0,
    discount: (x) => x.discount + x.bonus > 0,
  };
  const name = (x: LedgerVisit) => (x.nameless ? t("Ko'chadan kelgan") : x.client_name ?? v.clientOne);
  const needle = q.trim().toLowerCase();
  const rows = visits.filter((x) => match[filter](x)
    && (!needle || `${name(x)} ${x.member_name ?? ""} ${pickList(x.services, x.services_ru).join(" ")}`.toLowerCase().includes(needle)));
  const chips: [Filter, string][] = [["all", t("Hammasi")], ["walk_in", t("Ko'chadan")], ["debt", t("Qarzdorlar")],
    ["discount", t("Chegirma va bonus")]];
  const when = (x: LedgerVisit) => (withDate ? `${formatDate(x.starts_at).slice(0, 5)} ${formatTime(x.starts_at)}` : formatTime(x.starts_at));
  const paidHow = (x: LedgerVisit) => x.methods.map((m) => METHOD_LABELS[m] ?? m).join(", ");

  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h2 className="mr-auto text-sm font-medium">{v.clients}</h2>
        <input className={`${inputClass} mt-0 w-full sm:w-56`} type="search" placeholder={t("Ism, xizmat yoki xodim")}
          aria-label={t("Qidirish")} value={q} onChange={(e) => { setQ(e.target.value); setShown(PAGE); }} />
      </div>
      <div className="mb-3 flex flex-wrap gap-2">
        {chips.map(([id, label]) => (
          <button key={id} type="button" aria-pressed={filter === id} onClick={() => { setFilter(id); setShown(PAGE); }}
            className={`rounded-full border px-3 py-1 text-sm ${filter === id
              ? "border-primary bg-primary text-white" : "border-line bg-white hover:bg-page"}`}>
            {label} <span className="tabular-nums opacity-70">{visits.filter(match[id]).length}</span>
          </button>
        ))}
      </div>
      {rows.length === 0 ? <Empty>{visits.length === 0 ? t("Hali hech kim kelmagan") : t("Hech narsa topilmadi")}</Empty> : (
        <>
          {/* Telefon: kartochka */}
          <ul className="divide-y divide-line lg:hidden">
            {rows.slice(0, shown).map((x) => (
              <li key={x.id}>
                <button type="button" onClick={() => onOpen(x)} className="block w-full py-2.5 text-left text-sm hover:bg-page">
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="min-w-0 font-medium break-words">{name(x)}</span>
                    <span className={`shrink-0 font-semibold tabular-nums ${x.paid > 0 ? "text-success" : "text-muted"}`}>{formatMoney(x.paid)}</span>
                  </span>
                  <span className="mt-0.5 block text-xs text-muted break-words">
                    {[when(x), pickList(x.services, x.services_ru).join(", "), x.member_name].filter(Boolean).join(" · ")}
                  </span>
                  <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs tabular-nums text-muted">
                    <span>{t("Narxi: {a}", { a: formatMoney(x.price) })}</span>
                    {x.discount > 0 && <span>{t("Chegirma: {a}", { a: formatMoney(x.discount) })}</span>}
                    {x.bonus > 0 && <span>{t("Bonus: {a}", { a: formatMoney(x.bonus) })}</span>}
                    {x.methods.length > 0 && <span>{paidHow(x)}</span>}
                    {x.due > 0 && <Badge tone="red">{t("Qarz: {a}", { a: formatMoney(x.due) })}</Badge>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <table className="hidden w-full text-sm lg:table">
            <thead>
              <tr className="border-b border-line text-left text-xs text-muted">
                <th className="py-2 pr-3 font-medium">{t("Vaqt")}</th>
                <th className="py-2 pr-3 font-medium">{v.clientOne}</th>
                <th className="py-2 pr-3 font-medium">{t("Xizmat va xodim")}</th>
                {[t("Narxi"), t("Chegirma"), t("Bonus"), t("Olindi"), t("Qarz")].map((h) => (
                  <th key={h} className="py-2 pl-3 text-right font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.slice(0, shown).map((x) => (
                <tr key={x.id} className="cursor-pointer align-top hover:bg-page" onClick={() => onOpen(x)}>
                  <td className="py-2 pr-3 whitespace-nowrap tabular-nums text-muted">{when(x)}</td>
                  <td className="py-2 pr-3">
                    <button type="button" className="text-left font-medium break-words hover:underline"
                      onClick={(e) => { e.stopPropagation(); onOpen(x); }}>{name(x)}</button>
                    {x.source === "walk_in" && !x.nameless && <span className="block text-xs text-muted">{t("Ko'chadan")}</span>}
                  </td>
                  <td className="py-2 pr-3">
                    <span className="block break-words">{pickList(x.services, x.services_ru).join(", ")}</span>
                    <span className="block text-xs text-muted">{x.member_name}</span>
                  </td>
                  <td className="py-2 pl-3 text-right whitespace-nowrap tabular-nums">{formatMoney(x.price)}</td>
                  <td className="py-2 pl-3 text-right whitespace-nowrap tabular-nums">{dash(x.discount)}</td>
                  <td className="py-2 pl-3 text-right whitespace-nowrap tabular-nums">{dash(x.bonus)}</td>
                  <td className="py-2 pl-3 text-right whitespace-nowrap tabular-nums">
                    <span className={x.paid > 0 ? "font-medium text-success" : "text-muted"}>{formatMoney(x.paid)}</span>
                    {x.methods.length > 0 && <span className="block text-xs text-muted">{paidHow(x)}</span>}
                  </td>
                  <td className={`py-2 pl-3 text-right whitespace-nowrap tabular-nums ${x.due > 0 ? "font-medium text-danger" : ""}`}>{dash(x.due)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length > shown && (
            <Button variant="secondary" className="mt-3 w-full" onClick={() => setShown(shown + PAGE)}>
              {t("Yana {a} ta", { a: Math.min(PAGE, rows.length - shown) })}
            </Button>
          )}
        </>
      )}
    </Card>
  );
}
