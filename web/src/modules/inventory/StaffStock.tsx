// Xodimlarga ombordan tovar taqsimlash (backend: sql/075, /staff-stock).
// Direktor/administrator: kimga qancha berilgan, sarflangan, qaytarilgan va hozir qancha qolgan.
// Xodim: faqat o'ziga berilganlar va "Sarfladim" (server boshqasinikini bermaydi va o'zgartirtirmaydi).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent } from "react";

import { api, json } from "../../api/client";
import type { Membership } from "../../api/types";
import { formatDate, formatQty, formatTime } from "../../components/format";
import { Modal } from "../../components/Modal";
import { Badge, Button, Card, Empty, ErrorNote, inputClass, PageTitle, Spinner } from "../../components/ui";

import { t } from "../../i18n";

export interface StaffStockRow {
  member_id: number;
  member_name: string;
  member_title: string | null;
  product_id: number;
  product_name: string;
  unit: string;
  issued: number;
  used: number;
  returned: number;
  qty: number;
  is_low: boolean;
  updated_at: string;
}
interface StaffMove {
  id: number;
  member_id: number;
  member_name: string;
  product_name: string;
  unit: string;
  kind: "issue" | "usage" | "return";
  qty: number;
  note: string | null;
  created_by_name: string | null;
  created_at: string;
}
interface StaffMember { id: number; full_name: string; title: string | null; role: string }
type Kind = "issue" | "usage" | "return";

const KIND_LABELS: Record<Kind, string> = { issue: "Berildi", usage: "Sarflandi", return: "Omborga qaytdi" };

export function useRefreshStaffStock(businessId: number) {
  const queryClient = useQueryClient();
  return () => Promise.all(
    ["staff-stock", "staff-stock-moves", "products", "inventory-summary", "stock-moves"].map((key) =>
      queryClient.invalidateQueries({ queryKey: [key, businessId] })),
  );
}

export function useStaffMembers(businessId: number, enabled = true) {
  return useQuery({
    queryKey: ["staff-stock-members", businessId],
    queryFn: () => api<StaffMember[]>(`/businesses/${businessId}/staff-stock/members`),
    enabled,
    staleTime: 60_000,
  });
}

/** Kirim-chiqim oynasidagi "Xodimga berish" bo'limi */
export function IssueForm({ businessId, productId, unit, available, onDone }: {
  businessId: number;
  productId: number;
  unit: string;
  available: number;
  onDone: () => void;
}) {
  const refresh = useRefreshStaffStock(businessId);
  const members = useStaffMembers(businessId);
  const [member, setMember] = useState("");
  const [qty, setQty] = useState("");
  const [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: () => api(`/businesses/${businessId}/staff-stock`, json("POST", {
      kind: "issue", product_id: productId, member_id: Number(member), qty: Number(qty), note: note.trim() || null,
    })),
    onSuccess: async () => { await refresh(); onDone(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  const tooMuch = Number(qty) > available;

  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-sm">{t("Xodim")}
          <select className={inputClass} required value={member} onChange={(e) => setMember(e.target.value)} data-autofocus>
            <option value="">{t("Tanlang")}</option>
            {members.data?.map((m) => (
              <option key={m.id} value={m.id}>{m.full_name}{m.title ? ` — ${m.title}` : ""}</option>
            ))}
          </select>
        </label>
        <label className="block text-sm">{t("Miqdor ({a})", { a: unit })}
          <input className={inputClass} type="number" inputMode="decimal" required min={0.001} step={0.001}
            max={available} value={qty} onChange={(e) => setQty(e.target.value)} />
        </label>
      </div>
      {tooMuch && <p className="text-sm text-danger">{t("Omborda faqat {a} {b} bor", { a: formatQty(available), b: unit })}</p>}
      <label className="block text-sm">{t("Izoh (ixtiyoriy)")}
        <input className={inputClass} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {members.error && <ErrorNote error={members.error} />}
      {save.error && <ErrorNote error={save.error} />}
      <Button type="submit" disabled={save.isPending || tooMuch}>{t("Xodimga berish")}</Button>
    </form>
  );
}

/** Xodim qoldig'idan sarf yoki omborga qaytarish */
function StaffMoveDialog({ businessId, row, kind, self, onClose }: {
  businessId: number;
  row: StaffStockRow;
  kind: "usage" | "return";
  self: boolean;
  onClose: () => void;
}) {
  const refresh = useRefreshStaffStock(businessId);
  const [qty, setQty] = useState("");
  const [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: () => api(`/businesses/${businessId}/staff-stock`, json("POST", {
      kind, product_id: row.product_id, member_id: self ? null : row.member_id, qty: Number(qty), note: note.trim() || null,
    })),
    onSuccess: async () => { await refresh(); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  const tooMuch = Number(qty) > row.qty;

  return (
    <Modal title={`${row.product_name} — ${kind === "usage" ? t("Sarf") : t("Omborga qaytarish")}`} onClose={onClose}>
      <p className="mb-3 text-sm text-muted">
        {self ? t("Sizda qoldi: {a} {b}", { a: formatQty(row.qty), b: row.unit })
          : t("{n}da qoldi: {a} {b}", { n: row.member_name, a: formatQty(row.qty), b: row.unit })}
      </p>
      <form onSubmit={submit} className="space-y-3">
        <label className="block text-sm">{t("Miqdor ({a})", { a: row.unit })}
          <input className={inputClass} type="number" inputMode="decimal" required data-autofocus min={0.001} step={0.001}
            max={row.qty} value={qty} onChange={(e) => setQty(e.target.value)} />
        </label>
        {tooMuch && <p className="text-sm text-danger">{t("Qoldiqdan ortiq kiritib bo'lmaydi")}</p>}
        <label className="block text-sm">{t("Izoh (ixtiyoriy)")}
          <input className={inputClass} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder={kind === "usage" ? t("Masalan: mijoz, xizmat") : undefined} />
        </label>
        {save.error && <ErrorNote error={save.error} />}
        <Button type="submit" disabled={save.isPending || tooMuch}>{t("Saqlash")}</Button>
      </form>
    </Modal>
  );
}

function StockTable({ rows, showMember, actions }: {
  rows: StaffStockRow[];
  showMember: boolean;
  actions?: (r: StaffStockRow) => React.ReactNode;
}) {
  return (
    <ul className="divide-y divide-line text-sm">
      <li className="hidden grid-cols-[1fr_6rem_6rem_6rem_7rem_auto] gap-3 px-4 py-2 text-xs text-muted lg:grid">
        <span>{t("Tovar")}</span>
        <span className="text-right">{t("Berilgan")}</span>
        <span className="text-right">{t("Sarflangan")}</span>
        <span className="text-right">{t("Qaytarilgan")}</span>
        <span className="text-right">{t("Qoldi")}</span>
        <span />
      </li>
      {rows.map((r) => (
        <li key={`${r.member_id}-${r.product_id}`}
          className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 px-4 py-3 lg:grid-cols-[1fr_6rem_6rem_6rem_7rem_auto]">
          <span className="min-w-0">
            <span className="block font-medium break-words">{r.product_name}</span>
            {showMember && <span className="block text-xs text-muted">{r.member_name}{r.member_title ? ` · ${r.member_title}` : ""}</span>}
          </span>
          <span className="hidden text-right tabular-nums lg:block">{formatQty(r.issued)}</span>
          <span className="hidden text-right tabular-nums lg:block">{formatQty(r.used)}</span>
          <span className="hidden text-right tabular-nums lg:block">{formatQty(r.returned)}</span>
          <span className="text-right tabular-nums">
            <span className={`block font-semibold whitespace-nowrap ${r.is_low ? "text-warning" : ""}`}>{formatQty(r.qty)} {r.unit}</span>
            {r.is_low && <Badge tone="amber">{t("Kam qoldi")}</Badge>}
          </span>
          <span className="col-span-2 text-xs text-muted tabular-nums lg:hidden">
            {t("Berilgan {a} · Sarflangan {b} · Qaytarilgan {c}", { a: formatQty(r.issued), b: formatQty(r.used), c: formatQty(r.returned) })}
          </span>
          {actions && <span className="col-span-2 flex gap-2 lg:col-span-1">{actions(r)}</span>}
        </li>
      ))}
    </ul>
  );
}

function MovesList({ businessId, memberId, mine }: { businessId: number; memberId?: number | null; mine?: boolean }) {
  const params = new URLSearchParams({ limit: "30" });
  if (memberId) params.set("member_id", String(memberId));
  if (mine) params.set("mine", "true");
  const query = useQuery({
    queryKey: ["staff-stock-moves", businessId, memberId ?? null, !!mine],
    queryFn: () => api<StaffMove[]>(`/businesses/${businessId}/staff-stock/moves?${params}`),
  });
  if (query.isPending) return <Spinner />;
  if (query.error) return <ErrorNote error={query.error} />;
  if (!query.data.length) return <Empty>{t("Hali harakat yo'q")}</Empty>;
  return (
    <ul className="divide-y divide-line text-sm">
      {query.data.map((m) => (
        <li key={m.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2">
          <span className="w-28 shrink-0 text-xs text-muted tabular-nums">{formatDate(m.created_at)} {formatTime(m.created_at)}</span>
          <span className="min-w-0 flex-1">
            <span className="font-medium">{t(KIND_LABELS[m.kind])}</span> · {m.product_name}
            {!mine && <span className="text-muted"> · {m.member_name}</span>}
            {(m.note || m.created_by_name) && (
              <span className="block text-xs text-muted">{[m.note, m.created_by_name && t("Kiritdi: {a}", { a: m.created_by_name })].filter(Boolean).join(" · ")}</span>
            )}
          </span>
          <span className={`font-semibold tabular-nums ${m.kind === "issue" ? "text-success" : ""}`}>
            {m.kind === "issue" ? "+" : "−"}{formatQty(m.qty)} {m.unit}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Ombor sahifasidagi "Xodimlarda" tabi (direktor, administrator, omborchi) */
export function StaffStockView({ businessId, canManage }: { businessId: number; canManage: boolean }) {
  const [member, setMember] = useState<number | null>(null);
  const [lowOnly, setLowOnly] = useState(false);
  const [text, setText] = useState("");
  const [acting, setActing] = useState<{ row: StaffStockRow; kind: "usage" | "return" } | null>(null);
  const query = useQuery({
    queryKey: ["staff-stock", businessId],
    queryFn: () => api<StaffStockRow[]>(`/businesses/${businessId}/staff-stock`),
  });
  const all = query.data ?? [];
  const members = useMemo(() => {
    const seen = new Map<number, string>();
    all.forEach((r) => seen.set(r.member_id, r.member_name));
    return [...seen.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [all]);
  const needle = text.trim().toLowerCase();
  const rows = all.filter((r) => (member === null || r.member_id === member) && (!lowOnly || r.is_low)
    && (!needle || r.product_name.toLowerCase().includes(needle)));
  const lowCount = all.filter((r) => r.is_low).length;

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <select aria-label={t("Xodim")} className="rounded-lg border border-line bg-white px-2 py-2 text-sm"
          value={member ?? ""} onChange={(e) => setMember(e.target.value ? Number(e.target.value) : null)}>
          <option value="">{t("Barcha xodimlar")}</option>
          {members.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
        <input className="min-w-0 flex-1 rounded-lg border border-line bg-white px-3 py-2 text-sm" placeholder={t("Tovar nomi")}
          aria-label={t("Tovar nomi")} value={text} onChange={(e) => setText(e.target.value)} maxLength={60} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={lowOnly} onChange={(e) => setLowOnly(e.target.checked)} />
          {lowCount > 0 ? t("Faqat kam qolgan ({a})", { a: lowCount }) : t("Faqat kam qolgan")}
        </label>
      </div>
      <Card className="mb-4 p-0">
        {query.isPending && <Spinner />}
        {query.error && <ErrorNote error={query.error} />}
        {query.data && rows.length === 0 && (
          <Empty>{all.length === 0 ? t("Hali hech bir xodimga tovar berilmagan. «Kirim-chiqim» → «Xodimga berish»") : t("Topilmadi")}</Empty>
        )}
        {rows.length > 0 && (
          <StockTable rows={rows} showMember actions={canManage ? (r) => (
            <>
              <Button variant="secondary" disabled={r.qty <= 0} onClick={() => setActing({ row: r, kind: "usage" })}>{t("Sarf")}</Button>
              <Button variant="secondary" disabled={r.qty <= 0} onClick={() => setActing({ row: r, kind: "return" })}>{t("Qaytarish")}</Button>
            </>
          ) : undefined} />
        )}
      </Card>
      <Card>
        <h2 className="mb-2 font-medium">{t("Oxirgi harakatlar")}</h2>
        <MovesList businessId={businessId} memberId={member} />
      </Card>
      {acting && <StaffMoveDialog businessId={businessId} row={acting.row} kind={acting.kind} self={false} onClose={() => setActing(null)} />}
    </>
  );
}

/** Xodim paneli: "Tovarlarim" — faqat o'ziga berilganlar va sarf */
export function MyStockPage({ membership }: { membership: Membership }) {
  const b = membership.business_id;
  const [using, setUsing] = useState<StaffStockRow | null>(null);
  const query = useQuery({
    queryKey: ["staff-stock", b, "mine"],
    queryFn: () => api<StaffStockRow[]>(`/businesses/${b}/staff-stock?mine=true`),
  });
  const rows = query.data ?? [];
  const low = rows.filter((r) => r.is_low).length;

  return (
    <>
      <PageTitle title={t("Tovarlarim")} hint={t("Ombordan sizga berilgan tovarlar va qoldig'i")} />
      {low > 0 && (
        <p className="mb-3 rounded-xl bg-warning/10 px-4 py-3 text-sm text-warning">
          {t("{a} ta tovar kam qoldi — administratorga ayting", { a: low })}
        </p>
      )}
      <Card className="mb-4 p-0">
        {query.isPending && <Spinner />}
        {query.error && <ErrorNote error={query.error} />}
        {query.data && rows.length === 0 && <Empty>{t("Sizga hali tovar berilmagan")}</Empty>}
        {rows.length > 0 && (
          <StockTable rows={rows} showMember={false} actions={(r) => (
            <Button variant="secondary" disabled={r.qty <= 0} onClick={() => setUsing(r)}>{t("Sarfladim")}</Button>
          )} />
        )}
      </Card>
      <Card>
        <h2 className="mb-2 font-medium">{t("Oxirgi harakatlar")}</h2>
        <MovesList businessId={b} mine />
      </Card>
      {using && <StaffMoveDialog businessId={b} row={using} kind="usage" self onClose={() => setUsing(null)} />}
    </>
  );
}
