// Narxlar setkasi (faqat o'qish): xizmatlar x ustalar. Qabulxona/administrator/direktor bron qabul qilayotganda
// har bir ustaning narxi va vaqtini ko'rib turadi. Tahrirlash: Xizmatlar (umumiy narx) va Xodimlar (ustaga xos narx).
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useMemo, useState } from "react";

import { api } from "../../api/client";
import type { Membership } from "../../api/types";
import { formatDuration, formatMoney } from "../../components/format";
import { Card, Empty, ErrorNote, inputClass, PageTitle, Spinner } from "../../components/ui";
import { pick, t } from "../../i18n";

type GridService = { id: number; name: string; name_ru: string | null; category: string | null; category_ru: string | null; duration_min: number; price: number };
type GridStaff = { id: number; full_name: string; title: string | null };
type GridCell = { member_id: number; service_id: number; price: number; duration_min: number; custom_price: boolean; custom_duration: boolean };
type Grid = { services: GridService[]; staff: GridStaff[]; cells: GridCell[] };

export function PriceGridPage({ membership }: { membership: Membership }) {
  const [q, setQ] = useState("");
  const query = useQuery({
    queryKey: ["price-grid", membership.business_id],
    queryFn: () => api<Grid>(`/businesses/${membership.business_id}/price-grid`),
  });
  const data = query.data;
  const cell = useMemo(() => {
    const m = new Map<string, GridCell>();
    data?.cells.forEach((c) => m.set(`${c.member_id}:${c.service_id}`, c));
    return m;
  }, [data]);
  const groups = useMemo(() => {
    const term = q.trim().toLowerCase();
    const out: [string, GridService[]][] = [];
    for (const s of data?.services ?? []) {
      if (term && !`${s.name} ${s.name_ru ?? ""}`.toLowerCase().includes(term)) continue;
      const key = s.category ? pick(s.category, s.category_ru) : t("Boshqa");
      const g = out.find(([k]) => k === key);
      if (g) g[1].push(s); else out.push([key, [s]]);
    }
    return out;
  }, [data, q]);
  const canEdit = membership.permissions?.includes("services.manage");

  return (
    <>
      <PageTitle title={t("Narxlar setkasi")}
        hint={canEdit
          ? t("Har bir ustaning narxi va vaqti. O'zgartirish: Xizmatlar (umumiy narx) va Xodimlar (ustaga alohida narx)")
          : t("Har bir ustaning narxi va vaqti. Narxni direktor yoki administrator o'zgartiradi")} />
      {query.isPending && <Spinner />}
      {query.error && <ErrorNote error={query.error} />}
      {data && data.services.length === 0 && <Card><Empty>{t("Hali xizmat qo'shilmagan")}</Empty></Card>}
      {data && data.services.length > 0 && (
        <>
          <label className="relative mb-3 block max-w-sm">
            <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
            <span className="sr-only">{t("Qidirish")}</span>
            <input className={`${inputClass} pl-9`} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Xizmat nomi")} />
          </label>
          <p className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
            <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-full bg-primary" aria-hidden />{t("ustaga alohida narx yoki vaqt")}</span>
            <span>— {t("usta bu xizmatni bajarmaydi")}</span>
          </p>
          {groups.length === 0 && <Card><Empty>{t("Topilmadi")}</Empty></Card>}

          {/* Telefon: har bir xizmat — kartochka, ichida ustalar narxi */}
          <div className="space-y-4 md:hidden">
            {groups.map(([group, items]) => (
              <section key={group}>
                <h2 className="mb-1.5 px-1 text-xs font-semibold uppercase tracking-wide text-muted">{group}</h2>
                <ul className="space-y-2">
                  {items.map((s) => {
                    const rows = data.staff.map((m) => [m, cell.get(`${m.id}:${s.id}`)] as const).filter(([, c]) => c);
                    return (
                      <li key={s.id} className="rounded-xl border border-line bg-white p-3">
                        <div className="font-medium break-words">{pick(s.name, s.name_ru)}</div>
                        <div className="text-xs text-muted tabular-nums">{formatDuration(s.duration_min)} · {formatMoney(s.price)}</div>
                        {rows.length === 0 ? <p className="mt-2 text-xs text-muted">{t("Usta biriktirilmagan")}</p> : (
                          <ul className="mt-2 divide-y divide-line border-t border-line">
                            {rows.map(([m, c]) => (
                              <li key={m.id} className="flex items-center gap-2 py-1.5 text-sm">
                                <span className="min-w-0 flex-1 truncate">{m.full_name}</span>
                                <span className={`text-xs tabular-nums ${c!.custom_duration ? "text-primary" : "text-muted"}`}>{formatDuration(c!.duration_min)}</span>
                                <span className={`w-28 text-right font-medium tabular-nums ${c!.custom_price ? "text-primary" : ""}`}>{formatMoney(c!.price)}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
          </div>

          {/* Kompyuter/planshet: jadval, birinchi ustun yopishqoq */}
          {groups.length > 0 && (
            <div className="hidden overflow-x-auto rounded-xl border border-line bg-white md:block">
              <table className="w-full border-collapse text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-muted">
                    <th scope="col" className="sticky left-0 z-10 min-w-56 bg-white px-3 py-2 font-medium">{t("Xizmat")}</th>
                    {data.staff.map((m) => (
                      <th key={m.id} scope="col" className="min-w-36 px-3 py-2 text-right font-medium">
                        <span className="block text-navy">{m.full_name}</span>
                        {m.title && <span className="block font-normal">{m.title}</span>}
                      </th>
                    ))}
                  </tr>
                </thead>
                {groups.map(([group, items]) => (
                  <tbody key={group}>
                    <tr><th colSpan={data.staff.length + 1} scope="colgroup"
                      className="sticky left-0 bg-page px-3 py-1.5 text-left text-xs font-semibold uppercase tracking-wide text-muted">{group}</th></tr>
                    {items.map((s) => (
                      <tr key={s.id} className="border-b border-line last:border-0">
                        <th scope="row" className="sticky left-0 z-10 bg-white px-3 py-2 text-left font-normal">
                          <span className="block font-medium">{pick(s.name, s.name_ru)}</span>
                          <span className="block text-xs text-muted tabular-nums">{formatDuration(s.duration_min)} · {formatMoney(s.price)}</span>
                        </th>
                        {data.staff.map((m) => {
                          const c = cell.get(`${m.id}:${s.id}`);
                          return (
                            <td key={m.id} className="px-3 py-2 text-right tabular-nums">
                              {c ? (
                                <>
                                  <span className={`block font-medium ${c.custom_price ? "text-primary" : ""}`}>{formatMoney(c.price)}</span>
                                  <span className={`block text-xs ${c.custom_duration ? "text-primary" : "text-muted"}`}>{formatDuration(c.duration_min)}</span>
                                </>
                              ) : <span className="text-muted" aria-label={t("usta bu xizmatni bajarmaydi")}>—</span>}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                ))}
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
