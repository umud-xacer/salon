// Obunani uzaytirish: muddat va to'lov usuli (faqat Payme/Click). Summa qo'lda yozilmaydi — server tarif
// (tarmoq oylik narxi) va muddatdan hisoblaydi (/subscription/quote); tarixga aynan shu summa yoziladi.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, json } from "../../api/client";
import type { BusinessAdmin, RenewMethod, RenewQuote, SubscriptionMethod, SubscriptionPayment } from "../../api/types";
import { formatDate, formatMoney } from "../../components/format";
import { Button, Empty, ErrorNote, inputClass } from "../../components/ui";

import { t } from "../../i18n";
const RENEW_METHODS: Record<RenewMethod, string> = { payme: "Payme", click: "Click" };
// Tarixdagi eski yozuvlar uchun nomlar ham saqlanadi
export const PAYMENT_METHODS: Record<SubscriptionMethod, string> = {
  cash: t("Naqd"), card: t("Karta"), transfer: t("Bank o'tkazmasi"), free: t("Bepul"), ...RENEW_METHODS,
};

// 1 oy = 30 kun ... 12 oy = 365 kun (server ham shunday: 365 kun = 12 oylik narx)
const PERIODS: { months: number; days: number }[] = [
  { months: 1, days: 30 }, { months: 2, days: 60 }, { months: 3, days: 90 }, { months: 6, days: 180 }, { months: 12, days: 365 },
];

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h); }, [value, ms]);
  return v;
}

export function RenewForm({ business: b, onDone }: { business: BusinessAdmin; onDone: (r: BusinessAdmin) => void }) {
  const queryClient = useQueryClient();
  const [days, setDays] = useState("30");
  const [method, setMethod] = useState<RenewMethod>("payme");
  const [note, setNote] = useState("");
  const n = Number(days);
  const validDays = Number.isInteger(n) && n >= 1 && n <= 3660;
  const qDays = useDebounced(n, 250);

  const quote = useQuery({
    queryKey: ["superadmin", "renew-quote", b.id, qDays],
    queryFn: () => api<RenewQuote>(`/superadmin/businesses/${b.id}/subscription/quote?days=${qDays}`),
    enabled: Number.isInteger(qDays) && qDays >= 1 && qDays <= 3660,
  });
  const q = quote.data && quote.data.days === n ? quote.data : null;     // eski muddatniki ko'rsatilmasin

  const renew = useMutation({
    mutationFn: () => api<BusinessAdmin>(`/superadmin/businesses/${b.id}/subscription/renew`, json("POST", {
      days: n, method, amount: q!.amount, note: note.trim() || null,
    })),
    onSuccess: (r) => {
      setNote("");
      void queryClient.invalidateQueries({ queryKey: ["superadmin", "renew-quote", b.id] });
      onDone(r);
    },
    onError: () => { void quote.refetch(); },                // narx o'zgargan bo'lsa (409) — yangisi ko'rinsin
  });

  return (
    <form className="space-y-3 rounded-lg border border-line p-3"
      onSubmit={(e) => { e.preventDefault(); if (validDays && q) renew.mutate(); }}>
      <p className="font-medium">{t("Obunani uzaytirish")}</p>
      <div className="flex flex-wrap items-end gap-2">
        {PERIODS.map((p) => (
          <Button key={p.days} type="button" variant={days === String(p.days) ? "primary" : "secondary"} onClick={() => setDays(String(p.days))}>
            {t("{a} oy", { a: p.months })}
          </Button>
        ))}
        <label className="block w-24">{t("Kun")}
          <input className={inputClass} type="number" min={1} max={3660} required value={days} onChange={(e) => setDays(e.target.value)} />
        </label>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">{t("To'lov usuli")}
          <select className={inputClass} value={method} onChange={(e) => setMethod(e.target.value as RenewMethod)}>
            {Object.entries(RENEW_METHODS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <div>
          <span className="block">{t("Summa, so'm")}</span>
          <output className={`${inputClass} block bg-page font-semibold tabular-nums`} aria-live="polite">
            {!validDays ? "—" : q ? formatMoney(q.amount) : t("Hisoblanmoqda…")}
          </output>
        </div>
      </div>
      {q && (
        <div className="rounded-lg bg-page px-3 py-2 text-xs text-muted">
          <p>
            {t("Tarif: {a} · oyiga {b}", { a: q.plan_name ?? t("maxsus narx"), b: formatMoney(q.monthly) })}
            {" · "}
            {q.months ? t("{a} oy", { a: q.months }) : t("{a} kun (kunbay: oylik ÷ 30 × kun)", { a: q.days })}
            {q.discount_pct > 0 && ` · −${q.discount_pct}%`}
            {` = ${formatMoney(q.period_amount)}`}
          </p>
          {q.lines.length > 1 && (
            <ul className="mt-1 space-y-0.5">
              {q.lines.map((l, i) => (
                <li key={i} className="flex justify-between gap-3">
                  <span>{l.kind === "charges" ? t("To'lanmagan qarzlar") : l.label}</span>
                  <span className="tabular-nums">{formatMoney(l.amount)}{l.kind === "charges" ? "" : t("/oy")}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <label className="block">{t("Izoh (ixtiyoriy)")}
        <input className={inputClass} maxLength={300} placeholder={t("masalan, Payme tranzaksiya raqami")} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {quote.error && <ErrorNote error={quote.error} />}
      {renew.error && <ErrorNote error={renew.error} />}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={!validDays || !q || renew.isPending}>
          {t("+ {a} kun{b}", { a: validDays ? days : "?", b: q ? `, ${formatMoney(q.amount)}` : "" })}
        </Button>
        {renew.isSuccess && <span className="text-success">{t("Uzaytirildi")}</span>}
      </div>
    </form>
  );
}

export function PaymentHistory({ businessId }: { businessId: number }) {
  const q = useQuery({
    queryKey: ["superadmin", "subscription-payments", businessId],
    queryFn: () => api<SubscriptionPayment[]>(`/superadmin/businesses/${businessId}/subscription/payments`),
  });
  if (q.error) return <ErrorNote error={q.error} />;
  const rows = q.data ?? [];
  const total = rows.reduce((n, p) => n + p.amount, 0);
  return (
    <div>
      <p className="mb-1 flex flex-wrap justify-between gap-2 font-medium">
        <span>{t("To'lovlar tarixi")}</span>
        {rows.length > 0 && <span className="font-normal text-muted">{t("Jami: {a}", { a: formatMoney(total) })}</span>}
      </p>
      {q.isLoading ? null : rows.length === 0 ? <Empty>{t("Hali uzaytirilmagan")}</Empty> : (
        <ul className="divide-y divide-line">
          {rows.map((p) => (
            <li key={p.id} className="py-2">
              <div className="flex flex-wrap justify-between gap-x-3">
                <span>{t("{a} · +{b} kun", { a: formatDate(p.created_at), b: p.days })}</span>
                <span className="tabular-nums">{p.method === "free" ? t("Bepul") : `${formatMoney(p.amount)} · ${PAYMENT_METHODS[p.method]}`}</span>
              </div>
              <p className="text-xs text-muted">
                {t("{a} gacha{b}{c}", { a: formatDate(p.ends_at), b: p.created_by_name ? ` · ${p.created_by_name}` : "", c: p.note ? ` · ${p.note}` : "" })}
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
