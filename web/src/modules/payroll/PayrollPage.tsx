import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, json } from "../../api/client";
import type { AdvanceList, Compensation, Membership, Payroll, PayrollList } from "../../api/types";
import { formatDate, formatMoney, formatQty, todayIso } from "../../components/format";
import { roleLabel, useVocab } from "../vocab";
import { Modal } from "../../components/Modal";
import { Badge, Button, Card, Empty, ErrorNote, inputClass, PageTitle, Spinner, Tabs } from "../../components/ui";

import { dyn, t } from "../../i18n";
const STATUS: Record<string, { label: string; tone: "gray" | "amber" | "green" }> = {
  draft: { label: t("Qoralama"), tone: "gray" },
  approved: { label: t("Tasdiqlangan"), tone: "amber" },
  paid: { label: t("To'langan"), tone: "green" },
};

const StatusBadge = ({ status }: { status: string }) => (
  <Badge tone={STATUS[status]?.tone ?? "gray"}>{STATUS[status]?.label ?? status}</Badge>
);

export function PayrollPage({ membership }: { membership: Membership }) {
  const b = membership.business_id;
  const [tab, setTab] = useState<"payroll" | "advances" | "rates">("payroll");
  return (
    <>
      <PageTitle title={t("Oylik")} hint={t("Foiz haqiqatda tushgan puldan hisoblanadi")} />
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[{ id: "payroll", label: t("Oyliklar") }, { id: "advances", label: t("Avanslar") },
               { id: "rates", label: t("Stavkalar") }]}
      />
      {tab === "payroll" && <Payrolls businessId={b} />}
      {tab === "advances" && <Advances businessId={b} />}
      {tab === "rates" && <Rates businessId={b} />}
    </>
  );
}

// Avans: berilgan kuni Kassaga xarajat bo'lib tushadi, oylik hisoblanganda avtomatik ayiriladi
function Advances({ businessId }: { businessId: number }) {
  const queryClient = useQueryClient();
  const [month, setMonth] = useState(() => todayIso().slice(0, 7));
  const [giving, setGiving] = useState(false);
  const [asking, setAsking] = useState<number | null>(null);
  const query = useQuery({
    queryKey: ["advances", businessId, month],
    queryFn: () => api<AdvanceList>(`/businesses/${businessId}/payroll/advances?month=${month}`),
  });
  const refresh = async () => {
    await Promise.all(["advances", "payroll", "expenses", "cash-day"].map((k) =>
      queryClient.invalidateQueries({ queryKey: [k, businessId] })));
  };
  const cancel = useMutation({
    mutationFn: (id: number) => api(`/businesses/${businessId}/payroll/advances/${id}`, { method: "DELETE" }),
    onSuccess: async () => { setAsking(null); await refresh(); },
  });

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input type="month" aria-label={t("Oy")} className="rounded-lg border border-line bg-white px-2 py-2 text-sm"
          value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} />
        <Button onClick={() => setGiving(true)}>{t("Avans berish")}</Button>
      </div>
      {query.isPending && <Spinner />}
      {query.error && <ErrorNote error={query.error} />}
      {cancel.error && <div className="mb-3"><ErrorNote error={cancel.error} /></div>}
      {query.data && (
        <>
          <p className="mb-3 text-sm text-muted">
            {t("Hali oylikdan ayirilmagan:")}{" "}
            <b className="text-ink tabular-nums">{formatMoney(query.data.open_total)}</b>
          </p>
          {query.data.items.length === 0 ? (
            <Card><Empty>{t("Bu oyda avans berilmagan")}</Empty></Card>
          ) : (
            <ul className="divide-y divide-line rounded-xl border border-line bg-white">
              {query.data.items.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-sm">
                  <span className="min-w-0 flex-1 basis-40">
                    <span className="block font-medium break-words">{a.full_name}</span>
                    <span className="block text-xs text-muted break-words">
                      {formatDate(a.given_on)}
                      {a.carried ? ` · ${t("Oldingi davrdan qolgan avans")}` : a.note ? ` · ${a.note}` : ""}
                    </span>
                  </span>
                  {a.settled ? <Badge tone="green">{t("Oylikdan ayirilgan")}</Badge> : <Badge tone="amber">{t("Ayiriladi")}</Badge>}
                  <span className="font-medium tabular-nums">{formatMoney(a.amount)}</span>
                  {!a.settled && !a.carried && (asking === a.id ? (
                    <Button variant="danger" className="!px-2 !py-1 text-xs" disabled={cancel.isPending}
                      onClick={() => cancel.mutate(a.id)}>{t("Ha, bekor qilish")}</Button>
                  ) : (
                    <Button variant="danger" className="!px-2 !py-1 text-xs" onClick={() => setAsking(a.id)}>
                      {t("Bekor qilish")}
                    </Button>
                  ))}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-xs text-muted">
            {t("Avans berilgan kuni Kassaga xarajat bo'lib tushadi va oylikdan avtomatik ayiriladi. Oylikdan ortgani keyingi oyga ko'chadi.")}
          </p>
        </>
      )}
      {giving && <AdvanceDialog businessId={businessId} onClose={() => setGiving(false)}
        onDone={async () => { await refresh(); setGiving(false); }} />}
    </>
  );
}

function AdvanceDialog({ businessId, onClose, onDone }: {
  businessId: number;
  onClose: () => void;
  onDone: () => Promise<void>;
}) {
  const [memberId, setMemberId] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const staff = useQuery({
    queryKey: ["compensation", businessId],
    queryFn: () => api<Compensation[]>(`/businesses/${businessId}/payroll/compensation`),
  });
  const give = useMutation({
    mutationFn: () => api(`/businesses/${businessId}/payroll/advances`,
      json("POST", { member_id: Number(memberId), amount: Number(amount), note: note.trim() || null })),
    onSuccess: onDone,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    give.mutate();
  };

  return (
    <Modal title={t("Avans berish")} onClose={onClose}>
      {staff.isPending && <Spinner />}
      {staff.error && <ErrorNote error={staff.error} />}
      {staff.data && (
        <form onSubmit={submit} className="space-y-3">
          <label className="block text-sm">{t("Xodim")}
            <select className={inputClass} required value={memberId} onChange={(e) => setMemberId(e.target.value)}>
              <option value="" disabled>{t("Tanlang")}</option>
              {staff.data.map((c) => <option key={c.member_id} value={c.member_id}>{c.full_name}</option>)}
            </select>
          </label>
          <label className="block text-sm">{t("Summa")}
            <input className={inputClass} type="number" inputMode="numeric" required min={1} step={1} value={amount}
              onChange={(e) => setAmount(e.target.value)} />
          </label>
          <label className="block text-sm">{t("Izoh")}
            <input className={inputClass} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <p className="text-xs text-muted">{t("Pul bugungi Kassadan chiqadi (Avans xarajati).")}</p>
          {give.error && <ErrorNote error={give.error} />}
          <Button type="submit" disabled={give.isPending}>{t("Avans berish")}</Button>
        </form>
      )}
    </Modal>
  );
}

function Payrolls({ businessId }: { businessId: number }) {
  const queryClient = useQueryClient();
  const [month, setMonth] = useState(() => todayIso().slice(0, 7));
  const [open, setOpen] = useState<number | null>(null);
  const key = ["payroll", businessId, month];
  const query = useQuery({
    queryKey: key,
    queryFn: () => api<PayrollList>(`/businesses/${businessId}/payroll?month=${month}`),
  });
  const generate = useMutation({
    mutationFn: () => api(`/businesses/${businessId}/payroll/generate`, json("POST", { month })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
  });
  const items = query.data?.items;
  const current = items?.find((p) => p.id === open) ?? null;

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input type="month" aria-label={t("Oy")} className="rounded-lg border border-line bg-white px-2 py-2 text-sm"
          value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} />
        <Button disabled={generate.isPending} onClick={() => generate.mutate()}>
          {items?.length ? t("Qayta hisoblash") : t("Hisoblash")}
        </Button>
      </div>
      {generate.error && <div className="mb-3"><ErrorNote error={generate.error} /></div>}
      {query.isPending && <Spinner />}
      {query.error && <ErrorNote error={query.error} />}
      {query.data && (
        <>
          <p className="mb-3 text-sm text-muted">
            {t("Jami:")}{" "}<b className="text-ink tabular-nums">{formatMoney(query.data.total)}</b>
            {" · "}{t("To'langan:")}{" "}<span className="tabular-nums">{formatMoney(query.data.paid)}</span>
          </p>
          {items?.length === 0 ? (
            <Card><Empty>{t("Bu oy hisoblanmagan. Avval Stavkalarni kiriting, keyin Hisoblash ni bosing")}</Empty></Card>
          ) : (
            <ul className="divide-y divide-line rounded-xl border border-line bg-white">
              {items?.map((p) => (
                <li key={p.id}>
                  <button onClick={() => setOpen(p.id)}
                    className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-left text-sm hover:bg-page">
                    <span className="min-w-0 flex-1 basis-40">
                      <span className="block font-medium break-words">{p.full_name}</span>
                      <span className="block text-xs text-muted tabular-nums">
                        {t("Stavka {a} · Foiz {b}", { a: formatMoney(p.base_salary), b: formatMoney(p.commission) })}
                        {p.clients > 0 && ` · ${t("Tashriflar: {a}", { a: p.clients })}`}
                        {p.advances > 0 && ` · ${t("Avans: {a}", { a: formatMoney(p.advances) })}`}
                      </span>
                    </span>
                    <StatusBadge status={p.status} />
                    <span className="font-medium tabular-nums">{formatMoney(p.total)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {current && <PayrollDialog businessId={businessId} payroll={current} month={month} onClose={() => setOpen(null)} />}
    </>
  );
}

function PayrollDialog({ businessId, payroll: p, month, onClose }: {
  businessId: number;
  payroll: Payroll;
  month: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const url = `/businesses/${businessId}/payroll/${p.id}`;
  const [bonus, setBonus] = useState(String(p.bonus));
  const [deductions, setDeductions] = useState(String(p.deductions));
  const [note, setNote] = useState(p.note ?? "");
  const [confirmPay, setConfirmPay] = useState(false);

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["payroll", businessId, month] });
    await queryClient.invalidateQueries({ queryKey: ["expenses", businessId] });
    await queryClient.invalidateQueries({ queryKey: ["cash-day", businessId] });
  };
  const save = useMutation({
    mutationFn: () => api(url, json("PUT", { bonus: Number(bonus), deductions: Number(deductions),
                                             note: note.trim() || null })),
    onSuccess: refresh,
  });
  const action = useMutation({
    mutationFn: (kind: "approve" | "pay") => api(`${url}/${kind}`, json("POST", {})),
    onSuccess: refresh,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const dirty = Number(bonus) !== p.bonus || Number(deductions) !== p.deductions || (note.trim() || null) !== p.note;

  return (
    <Modal title={p.full_name} onClose={onClose}>
      <dl className="grid grid-cols-[1fr_auto] gap-y-1 text-sm">
        {((p.worked_days ?? 0) > 0 || (p.penalties ?? 0) > 0) && (
          <>
            <dt className="text-muted">{t("Tabel")}</dt>
            <dd className="text-right tabular-nums">{t("{a} kun · {b} soat", { a: p.worked_days ?? 0, b: Math.round((p.worked_minutes ?? 0) / 6) / 10 })}</dd>
            {((p.late_count ?? 0) > 0 || (p.absent_days ?? 0) > 0) && (
              <>
                <dt className="text-muted">{t("Kechikish / kelmagan")}</dt>
                <dd className="text-right tabular-nums text-danger">{p.late_count ?? 0} / {p.absent_days ?? 0}</dd>
              </>
            )}
            {(p.penalties ?? 0) > 0 && (
              <>
                <dt className="text-muted">{t("Jarima (stavkadan ayirildi)")}</dt>
                <dd className="text-right tabular-nums text-danger">−{formatMoney(p.penalties ?? 0)}</dd>
              </>
            )}
          </>
        )}
        <dt className="text-muted">{t("Stavka")}</dt>
        <dd className="text-right tabular-nums">{formatMoney(p.base_salary)}</dd>
        <dt className="text-muted">{t("Tushum ({a}% foiz)", { a: formatQty(p.commission_percent) })}</dt>
        <dd className="text-right tabular-nums">{formatMoney(p.revenue)}</dd>
        <dt className="text-muted">{t("Foiz")}</dt>
        <dd className="text-right tabular-nums">{formatMoney(p.commission)}</dd>
        <dt className="text-muted">{t("Pul tushgan tashriflar")}</dt>
        <dd className="text-right tabular-nums">{p.clients}</dd>
        {p.advances > 0 && (
          <>
            <dt className="text-muted">{p.status === "draft" ? t("Avans (ayiriladi)") : t("Avans (ayirilgan)")}</dt>
            <dd className="text-right tabular-nums">−{formatMoney(p.advances)}</dd>
          </>
        )}
        <dt className="font-medium">{t("Jami")}</dt>
        <dd className="text-right font-medium tabular-nums">{formatMoney(p.total)}</dd>
      </dl>
      {p.status === "draft" ? (
        <form onSubmit={submit} className="mt-4 space-y-3 border-t border-line pt-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-sm">{t("Bonus")}
              <input className={inputClass} type="number" inputMode="numeric" required min={0} step={1} value={bonus}
                onChange={(e) => setBonus(e.target.value)} />
            </label>
            <label className="block text-sm">{t("Ushlanma (jarima va boshqalar)")}
              <input className={inputClass} type="number" inputMode="numeric" required min={0} step={1} value={deductions}
                onChange={(e) => setDeductions(e.target.value)} />
            </label>
          </div>
          <label className="block text-sm">{t("Izoh")}
            <input className={inputClass} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <Button type="submit" variant="secondary" disabled={save.isPending || !dirty}>{t("Saqlash")}</Button>
        </form>
      ) : (
        <div className="mt-4 border-t border-line pt-4 text-sm">
          <p>{t("Bonus: {a} · Ushlanma: {b}", { a: formatMoney(p.bonus), b: formatMoney(p.deductions) })}</p>
          {p.note && <p className="mt-1 text-muted break-words">{p.note}</p>}
          {p.paid_at && <p className="mt-1 text-muted">{t("To'langan: {a}", { a: formatDate(p.paid_at) })}</p>}
        </div>
      )}
      {(save.error || action.error) && <div className="mt-3"><ErrorNote error={save.error ?? action.error} /></div>}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <StatusBadge status={p.status} />
        {p.status === "draft" && (
          <Button type="button" disabled={action.isPending || dirty} onClick={() => action.mutate("approve")}>
            {t("Tasdiqlash")}
          </Button>
        )}
        {p.status === "approved" && (confirmPay ? (
          <Button type="button" disabled={action.isPending} onClick={() => action.mutate("pay")}>
            {t("Ha, {a} to'landi", { a: formatMoney(p.total) })}
          </Button>
        ) : (
          <Button type="button" onClick={() => setConfirmPay(true)}>{t("To'landi deb belgilash")}</Button>
        ))}
      </div>
      {p.status === "draft" && dirty && <p className="mt-2 text-xs text-muted">{t("Tasdiqlashdan oldin saqlang.")}</p>}
      {p.status === "draft" && !dirty && <p className="mt-2 text-xs text-muted">{t("Tasdiqlangach, oylik o'zgartirilmaydi.")}</p>}
      {p.status === "approved" && <p className="mt-2 text-xs text-muted">{t("To'langan oylik Xarajatlarga tushadi.")}</p>}
    </Modal>
  );
}

function Rates({ businessId }: { businessId: number }) {
  const v = useVocab();
  const [editing, setEditing] = useState<Compensation | null>(null);
  const query = useQuery({
    queryKey: ["compensation", businessId],
    queryFn: () => api<Compensation[]>(`/businesses/${businessId}/payroll/compensation`),
  });

  if (query.isPending) return <Spinner />;
  if (query.error) return <ErrorNote error={query.error} />;
  return (
    <>
      <ul className="divide-y divide-line rounded-xl border border-line bg-white">
        {query.data.map((c) => (
          <li key={c.member_id}>
            <button onClick={() => setEditing(c)}
              className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-left text-sm hover:bg-page">
              <span className="min-w-0 flex-1 basis-40">
                <span className="block font-medium break-words">{c.full_name}</span>
                <span className="block text-xs text-muted">{roleLabel(c.role, v)}{c.title ? ` · ${dyn(c.title)}` : ""}</span>
              </span>
              <span className="tabular-nums">
                {c.pay_type === "daily" ? t("{a} / kun", { a: formatMoney(c.daily_rate ?? 0) })
                  : c.pay_type === "hourly" ? t("{a} / soat", { a: formatMoney(c.hourly_rate ?? 0) }) : formatMoney(c.base_salary)}
              </span>
              <span className="text-muted tabular-nums">{formatQty(c.commission_percent)}%</span>
            </button>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted">{t("Yangi stavka keyingi hisoblashda qo'llanadi, tasdiqlangan oylik o'zgarmaydi.")}</p>
      {editing && <RateDialog businessId={businessId} rate={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function RateDialog({ businessId, rate, onClose }: { businessId: number; rate: Compensation; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [base, setBase] = useState(String(rate.base_salary));
  const [percent, setPercent] = useState(String(rate.commission_percent));
  const [payType, setPayType] = useState(rate.pay_type ?? "monthly");
  const [daily, setDaily] = useState(String(rate.daily_rate ?? 0));
  const [hourly, setHourly] = useState(String(rate.hourly_rate ?? 0));
  const [latePen, setLatePen] = useState(String(rate.late_penalty ?? 0));
  const [absentPen, setAbsentPen] = useState(String(rate.absence_penalty ?? 0));
  const save = useMutation({
    mutationFn: () => api(`/businesses/${businessId}/payroll/compensation/${rate.member_id}`,
      json("PUT", { base_salary: Number(base), commission_percent: Number(percent), pay_type: payType,
                    daily_rate: Number(daily), hourly_rate: Number(hourly), late_penalty: Number(latePen),
                    absence_penalty: Number(absentPen) })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["compensation", businessId] });
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <Modal title={rate.full_name} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <label className="block text-sm">{t("Ish haqi turi")}
          <select className={inputClass} value={payType} onChange={(e) => setPayType(e.target.value as typeof payType)}>
            <option value="monthly">{t("Oylik (belgilangan)")}</option>
            <option value="daily">{t("Kunbay — tabeldagi ishlagan kunlar bo'yicha")}</option>
            <option value="hourly">{t("Soatbay — tabeldagi ishlagan soatlar bo'yicha")}</option>
          </select>
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          {payType === "monthly" && (
            <label className="block text-sm">{t("Oylik stavka (so'm)")}
              <input className={inputClass} type="number" inputMode="numeric" required data-autofocus min={0} step={1}
                value={base} onChange={(e) => setBase(e.target.value)} />
            </label>
          )}
          {payType === "daily" && (
            <label className="block text-sm">{t("Bir kunlik stavka (so'm)")}
              <input className={inputClass} type="number" inputMode="numeric" required min={0} value={daily} onChange={(e) => setDaily(e.target.value)} />
            </label>
          )}
          {payType === "hourly" && (
            <label className="block text-sm">{t("Bir soatlik stavka (so'm)")}
              <input className={inputClass} type="number" inputMode="numeric" required min={0} value={hourly} onChange={(e) => setHourly(e.target.value)} />
            </label>
          )}
          <label className="block text-sm">{t("Foiz (%)")}
            <input className={inputClass} type="number" inputMode="decimal" required min={0} max={100} step={0.01}
              value={percent} onChange={(e) => setPercent(e.target.value)} />
          </label>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm">{t("Har kechikish uchun jarima (so'm)")}
            <input className={inputClass} type="number" inputMode="numeric" min={0} value={latePen} onChange={(e) => setLatePen(e.target.value)} />
          </label>
          <label className="block text-sm">{t("Har kelmagan kun uchun jarima (so'm)")}
            <input className={inputClass} type="number" inputMode="numeric" min={0} value={absentPen} onChange={(e) => setAbsentPen(e.target.value)} />
          </label>
        </div>
        <p className="text-xs text-muted">{t("Jarimalar tabeldan olinadi (Xodimlar tabeli bo'limi) va asosiy maoshdan ayiriladi.")}</p>
        {save.error && <ErrorNote error={save.error} />}
        <Button type="submit" disabled={save.isPending}>{t("Saqlash")}</Button>
      </form>
    </Modal>
  );
}

export function MyPayrollPage({ membership }: { membership: Membership }) {
  const query = useQuery({
    queryKey: ["my-payroll", membership.business_id],
    queryFn: () => api<Payroll[]>(`/businesses/${membership.business_id}/my-payroll`),
  });
  return (
    <>
      <PageTitle title={t("Oyliklarim")} hint={t("Tasdiqlangan oyliklar")} />
      <MyEarningsCard businessId={membership.business_id} />
      {query.isPending && <Spinner />}
      {query.error && <ErrorNote error={query.error} />}
      {query.data?.length === 0 && <Card><Empty>{t("Hali tasdiqlangan oylik yo'q")}</Empty></Card>}
      {query.data && query.data.length > 0 && (
        <ul className="divide-y divide-line rounded-xl border border-line bg-white">
          {query.data.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-sm">
              <span className="min-w-0 flex-1 basis-40">
                <span className="block font-medium tabular-nums">{p.period_start.slice(5, 7)}.{p.period_start.slice(0, 4)}</span>
                <span className="block text-xs text-muted tabular-nums">
                  {t("Stavka {a} · Bonus {c} · Ushlanma {d}", { a: formatMoney(p.base_salary), c: formatMoney(p.bonus), d: formatMoney(p.deductions) })}
                  {p.commission > 0 && <span className="block">{t("Foiz: {a}% × {b} = {c}", { a: p.commission_percent, b: formatMoney(p.revenue), c: formatMoney(p.commission) })}</span>}
                  {p.advances > 0 && ` · ${t("Avans: {a}", { a: formatMoney(p.advances) })}`}
                </span>
              </span>
              <StatusBadge status={p.status} />
              <span className="font-medium tabular-nums">{formatMoney(p.total)}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}


/** Xodimning "Shu oy" kartasi (TZ 2026-12-11): hisobotdagi bilan bir xil formula, ikki qatorda.
 *  Xizmatlar − chegirma = summa; summa × foiz = sizga (taxminiy — aniq oylik to'langan summalar bo'yicha). */
export function MyEarningsCard({ businessId }: { businessId: number }) {
  const q = useQuery({
    queryKey: ["my-earnings", businessId],
    queryFn: () => api<{ completed: number; awaiting_payment?: number; gross: number; discount: number; revenue: number;
                         commission_percent: number | null; commission: number | null }>(`/businesses/${businessId}/my-earnings`),
  });
  const e = q.data;
  if (!e || (e.completed === 0 && !e.awaiting_payment)) return null;
  return (
    <Card className="mb-4">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-sm font-medium">{t("Shu oy")}</h2>
        <span className="text-xs text-muted">{t("{a} ta bajarilgan bron", { a: e.completed })}</span>
      </div>
      <p className="mt-2 text-sm tabular-nums">
        {e.discount > 0
          ? t("Xizmatlar {a} − chegirma {b} = {c}", { a: formatMoney(e.gross), b: formatMoney(e.discount), c: formatMoney(e.revenue) })
          : t("Xizmatlar summasi: {a}", { a: formatMoney(e.revenue) })}
      </p>
      {e.commission_percent && (
        <p className="mt-1 text-base font-semibold tabular-nums">
          {t("Sizga: {a} × {b}% = {c}", { a: formatMoney(e.revenue), b: e.commission_percent, c: formatMoney(e.commission ?? 0) })}
        </p>
      )}
      {(e.awaiting_payment ?? 0) > 0 && (
        <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
          {t("Yana {a} ta yakunlangan bron to'lovi tasdiqlanmagan — «To'lov qabul qilindi» bosilgach summaga qo'shiladi.", { a: e.awaiting_payment ?? 0 })}
        </p>
      )}
      <p className="mt-2 text-xs text-muted">{t("Taxminiy. Aniq summa oylik tasdiqlanganda (to'langan summalar bo'yicha) chiqadi.")}</p>
    </Card>
  );
}
