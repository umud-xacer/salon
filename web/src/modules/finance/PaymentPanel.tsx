// Bitta bron to'lovi: qolgan qarz, to'lov qabul qilish, qaytarish. Kalendar va Kassa oynalarida bir xil ishlaydi.
// Yakunlangan bron: "To'lov qabul qilindi" — qolgan qarz bitta to'lov bo'lib yoziladi va bron tasdiqlanadi; hisobot,
// "Shu oy" va oylikka faqat shundan keyin tushadi (sql/080). Takroriy bosishdan server ham himoyalaydi.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent } from "react";

import { api, json } from "../../api/client";
import type { AppointmentPayments, Membership, Payment } from "../../api/types";
import { formatMoney, formatTime, METHOD_LABELS } from "../../components/format";
import { Badge, Button, ErrorNote, inputClass, Spinner } from "../../components/ui";

import { MoneyInput } from "./MoneyInput";
import { t } from "../../i18n";
export function PaymentPanel({ membership, appointmentId, onPaid }: {
  membership: Membership;
  appointmentId: number;
  onPaid?: () => void;
}) {
  const b = membership.business_id;
  const url = `/businesses/${b}/appointments/${appointmentId}/payments`;
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["payments", b, appointmentId], queryFn: () => api<AppointmentPayments>(url) });

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["payments", b, appointmentId] });
    await queryClient.invalidateQueries({ queryKey: ["cash-day", b] });
    await queryClient.invalidateQueries({ queryKey: ["reports", b] });
    await queryClient.invalidateQueries({ queryKey: ["appointments", b] });
    await queryClient.invalidateQueries({ queryKey: ["calendar", b] });
  };
  const [partial, setPartial] = useState(false);

  if (query.isPending) return <Spinner />;
  if (query.error) return <div className="mt-3"><ErrorNote error={query.error} /></div>;
  const data = query.data;
  // payments.accept_own — qabulxonasiz muassasada xodim o'z mijozidan (panel faqat o'z bronlarini ochadi, baza ham tekshiradi)
  const canAccept = membership.permissions.includes("payments.accept") || membership.permissions.includes("payments.accept_own");
  const canRefund = membership.permissions.includes("payments.refund");
  // Ish yakunlangan, to'lov hali tasdiqlanmagan — asosiy amal "To'lov qabul qilindi"
  const awaiting = data.payable && data.status === "completed" && !data.payment_confirmed_at;

  return (
    <section className="mt-5 border-t border-line pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">{t("To'lov")}</h3>
        {data.payment_confirmed_at ? (
          <Badge tone="green">{t("To'lov qabul qilindi · {a}", { a: formatTime(data.payment_confirmed_at) })}</Badge>
        ) : data.due === 0 ? <Badge tone="green">{t("To'langan")}</Badge> : (
          <span className="text-sm">{t("Qolgan:")}{" "}<b className="tabular-nums">{formatMoney(data.due)}</b></span>
        )}
      </div>
      <PriceLines data={data} url={`/businesses/${b}/appointments/${appointmentId}/discount`} onDone={refresh}
        canEdit={membership.permissions.includes("payments.accept") && data.payable && !data.payment_confirmed_at} />
      {data.payments.length > 0 && (
        <ul className="mt-2 divide-y divide-line text-sm">
          {data.payments.map((p) => (
            <PaymentRow key={p.id} businessId={b} payment={p} canRefund={canRefund} onRefunded={refresh} />
          ))}
        </ul>
      )}
      {awaiting && canAccept && (
        <ConfirmPaid key={data.due} url={`/businesses/${b}/appointments/${appointmentId}/payment-received`}
          due={data.due} onDone={async () => { await refresh(); onPaid?.(); }} />
      )}
      {awaiting && !canAccept && (
        <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
          {t("Ish yakunlangan, to'lov hali tasdiqlanmagan. Kassa yoki qabulxona «To'lov qabul qilindi»ni bosgach hisobotga tushadi.")}
        </p>
      )}
      {canAccept && data.payable && data.due > 0 && (!awaiting || partial) && (
        <AcceptForm key={data.due} url={url} due={data.due}
          onDone={async () => { await refresh(); onPaid?.(); }} />
      )}
      {awaiting && canAccept && data.due > 0 && !partial && (
        <button type="button" className="mt-2 text-xs text-muted underline" onClick={() => setPartial(true)}>
          {t("Qismlab to'lash")}
        </button>
      )}
    </section>
  );
}

/** Narx − chegirma − bonus = to'lanadi. Kassir to'lovgacha chegirma va bonusni so'mda yozadi (sql/092) */
function PriceLines({ data, url, canEdit, onDone }: {
  data: AppointmentPayments;
  url: string;
  canEdit: boolean;
  onDone: () => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [discount, setDiscount] = useState(data.discount);
  const [bonus, setBonus] = useState(data.bonus);
  const save = useMutation({
    mutationFn: () => api(url, json("PUT", { discount, bonus })),
    onSuccess: async () => { setEditing(false); await onDone(); },
  });
  const left = data.price - data.paid;                 // olingan puldan pastga tushib bo'lmaydi
  const line = (label: string, value: string, strong = false) => (
    <div className={`flex justify-between gap-3 ${strong ? "font-medium" : "text-muted"}`}>
      <dt>{label}</dt><dd className="tabular-nums">{value}</dd>
    </div>
  );
  return (
    <div className="mt-2 rounded-lg bg-page px-3 py-2 text-sm">
      <dl className="space-y-0.5">
        {line(t("Narxi"), formatMoney(data.price))}
        {data.discount > 0 && line(t("Chegirma"), `− ${formatMoney(data.discount)}`)}
        {data.bonus > 0 && line(t("Bonus"), `− ${formatMoney(data.bonus)}`)}
        {(data.discount > 0 || data.bonus > 0) && line(t("To'lanadi"), formatMoney(data.total), true)}
      </dl>
      {canEdit && !editing && (
        <button type="button" className="mt-1.5 text-xs font-medium text-primary hover:underline"
          onClick={() => { setDiscount(data.discount); setBonus(data.bonus); save.reset(); setEditing(true); }}>
          {data.discount + data.bonus > 0 ? t("Chegirma yoki bonusni o'zgartirish") : t("Chegirma yoki bonus yozish")}
        </button>
      )}
      {editing && (
        <form className="mt-2 space-y-2 border-t border-line pt-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <div className="grid grid-cols-2 gap-3">
            <MoneyInput label={t("Chegirma, so'm")} value={discount} onChange={setDiscount} max={left - bonus} />
            <MoneyInput label={t("Bonus, so'm")} value={bonus} onChange={setBonus} max={left - discount} />
          </div>
          {save.error && <ErrorNote error={save.error} />}
          <div className="flex gap-2">
            <Button type="submit" disabled={save.isPending || discount + bonus > left}>{t("Saqlash")}</Button>
            <Button type="button" variant="secondary" onClick={() => setEditing(false)}>{t("Bekor qilish")}</Button>
          </div>
        </form>
      )}
    </div>
  );
}

/** "To'lov qabul qilindi": usul tanlanadi, so'ng tasdiq so'raladi (tasodifiy bosish pul yozmasin) */
function ConfirmPaid({ url, due, onDone }: { url: string; due: number; onDone: () => Promise<void> }) {
  const [method, setMethod] = useState("cash");
  const [asking, setAsking] = useState(false);
  const sent = useRef(false);            // tez ketma-ket bosish — bitta so'rov (server ham dublikat yozmaydi)
  const confirm = useMutation({
    mutationFn: () => api(url, json("POST", { method })),
    onSuccess: onDone,
  });
  return (
    <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/60 px-3 py-3">
      <p className="text-sm">
        {due > 0
          ? t("Ish yakunlandi. Mijozdan {a} olindimi?", { a: formatMoney(due) })
          : t("Ish yakunlandi, qarz qolmagan — tasdiqlang.")}
      </p>
      {due > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {Object.entries(METHOD_LABELS).map(([code, label]) => (
            <button key={code} type="button" disabled={confirm.isPending} onClick={() => setMethod(code)}
              className={`rounded-full border px-3 py-1 text-sm ${method === code
                ? "border-primary bg-primary text-white" : "border-line bg-white hover:bg-page"}`}>
              {label}
            </button>
          ))}
        </div>
      )}
      {confirm.error && <div className="mt-2"><ErrorNote error={confirm.error} /></div>}
      <div className="mt-3 flex flex-wrap gap-2">
        {!asking ? (
          <Button onClick={() => setAsking(true)}>{t("To'lov qabul qilindi")}</Button>
        ) : (
          <>
            <Button disabled={confirm.isPending} onClick={() => {
              if (sent.current) return;
              sent.current = true;
              confirm.mutate(undefined, { onError: () => { sent.current = false; } });
            }}>
              {due > 0
                ? t("Ha, {a} · {b}", { a: formatMoney(due), b: METHOD_LABELS[method] ?? method })
                : t("Ha, tasdiqlayman")}
            </Button>
            <Button variant="secondary" disabled={confirm.isPending} onClick={() => setAsking(false)}>{t("Yo'q")}</Button>
          </>
        )}
      </div>
    </div>
  );
}

function AcceptForm({ url, due, onDone }: { url: string; due: number; onDone: () => Promise<void> }) {
  const [amount, setAmount] = useState(String(due));
  const [method, setMethod] = useState("cash");
  const accept = useMutation({
    mutationFn: () => api(url, json("POST", { amount: Number(amount), method })),
    onSuccess: onDone,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    accept.mutate();
  };

  return (
    <form onSubmit={submit} className="mt-3 space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-sm">{t("Summa")}
          <input className={inputClass} type="number" inputMode="numeric" required min={1} max={due} step={1}
            value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <label className="block text-sm">{t("Usul")}
          <select className={inputClass} value={method} onChange={(e) => setMethod(e.target.value)}>
            {Object.entries(METHOD_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </select>
        </label>
      </div>
      {accept.error && <ErrorNote error={accept.error} />}
      <Button type="submit" disabled={accept.isPending}>{t("To'lovni qabul qilish")}</Button>
    </form>
  );
}

export function PaymentRow({ businessId, payment: p, canRefund, showClient, onRefunded }: {
  businessId: number;
  payment: Payment;
  canRefund: boolean;
  showClient?: boolean;
  onRefunded: () => Promise<void>;
}) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const refund = useMutation({
    mutationFn: () => api(`/businesses/${businessId}/payments/${p.id}/refund`, json("POST", { reason: reason.trim() })),
    onSuccess: onRefunded,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    refund.mutate();
  };

  return (
    <li className="py-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-muted tabular-nums">{formatTime(p.paid_at)}</span>
        <span>{METHOD_LABELS[p.method] ?? p.method}</span>
        {showClient && <span className="min-w-0 flex-1 truncate">{p.client_name}</span>}
        <span className={`ml-auto tabular-nums ${p.status === "refunded" ? "text-muted line-through" : ""}`}>
          {formatMoney(p.amount)}
        </span>
        {p.status === "refunded" && <Badge tone="red">{t("Qaytarilgan")}</Badge>}
        {p.status === "paid" && canRefund && !asking && (
          <Button variant="danger" className="!px-2 !py-1 text-xs" onClick={() => setAsking(true)}>{t("Qaytarish")}</Button>
        )}
      </div>
      <p className="mt-0.5 text-xs text-muted">
        {p.received_by_name ?? t("Super Admin")}
        {p.refund_reason && t(" · Sabab: {a}", { a: p.refund_reason })}
      </p>
      {asking && p.status === "paid" && (
        <form onSubmit={submit} className="mt-2 space-y-2">
          <label className="block text-sm">{t("Qaytarish sababi")}
            <input className={inputClass} required minLength={3} maxLength={500} autoFocus value={reason}
              onChange={(e) => setReason(e.target.value)} />
          </label>
          {refund.error && <ErrorNote error={refund.error} />}
          <div className="flex gap-2">
            <Button type="submit" variant="danger" disabled={refund.isPending}>{t("Qaytarishni tasdiqlash")}</Button>
            <Button type="button" variant="secondary" onClick={() => setAsking(false)}>{t("Yo'q")}</Button>
          </div>
        </form>
      )}
    </li>
  );
}
