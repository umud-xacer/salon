// Super Admin: yordam boti murojaatlari va muammolar analitikasi (backend: app/api/v1/support.py, sql/104).
// Yuqorida — eng ko'p uchrayotgan muammolar (toifa + ekran + platforma, nechta odamda); pastda — murojaatlar ro'yxati,
// har birini ochib to'liq matn, qurilma va holatni boshqarish. "Tuzatildi" — foydalanuvchiga uzr bilan xabar,
// "O'rinsiz" — "qaytadan tekshirib ko'ring" javobi ketadi (ixtiyoriy izoh ham qo'shiladi).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LifeBuoy } from "lucide-react";
import { useState } from "react";

import { api, json } from "../../api/client";
import { formatDate, formatTime } from "../../components/format";
import { Badge, Button, Card, Empty, ErrorNote, PageTitle, Spinner } from "../../components/ui";
import { t } from "../../i18n";

type Status = "new" | "investigating" | "fixed" | "invalid" | "closed";
type Ticket = {
  id: number; category: string; message: string; status: Status; admin_note: string | null; created_at: string;
  resolved_at: string | null; platform: string; screen: string | null; app_version: string | null; device: string | null;
  contact: string | null; who: string | null; user_id: number | null; updated_at: string;
  account: string | null; about_phone: string | null; about_who: string | null;
};
type Summary = {
  total: number; open: number; fixed: number; invalid: number; last_7d: number;
  groups: { category: string; screen: string | null; platform: string; tickets: number; people: number; open: number; last_at: string }[];
};

export const SUPPORT_SUMMARY_KEY = ["superadmin", "support", "summary"];

const CAT: Record<string, string> = {
  map: t("Xarita / joylashuv"), password: t("Parol"), signup: t("Ro'yxatdan o'tish"), push: t("Bildirishnomalar"),
  booking: t("Bron"), payment: t("To'lov"), account: t("Hisob / kirish"), feature: t("Yangi funksiya taklifi"), other: t("Boshqa"),
};
const PLATFORM: Record<string, string> = { web: "chronix.uz", android: "Android", ios: "iOS", panel: t("Veb-panel") };
const STATUS: Record<Status, [string, "green" | "red" | "amber" | "gray"]> = {
  new: [t("Yangi"), "red"], investigating: [t("O'rganilmoqda"), "amber"], fixed: [t("Tuzatildi"), "green"],
  invalid: [t("O'rinsiz"), "gray"], closed: [t("Yopilgan"), "gray"],
};

export function SupportPage() {
  const qc = useQueryClient();
  const [filter, setFilter] = useState<Status | "">("");
  const [openId, setOpenId] = useState<number | null>(null);
  const summary = useQuery({ queryKey: SUPPORT_SUMMARY_KEY, queryFn: () => api<Summary>("/superadmin/support/summary") });
  const list = useQuery({
    queryKey: ["superadmin", "support", "tickets", filter],
    queryFn: () => api<Ticket[]>(`/superadmin/support/tickets${filter ? `?status=${filter}` : ""}`),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["superadmin", "support"] });
  const s = summary.data;

  return (
    <div>
      <PageTitle title={t("Murojaatlar")} hint={t("Yordam botiga yozilgan muammolar: foydalanuvchilar nimadan qiynalayotgani va nima kerakligi")} />
      {s && (
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
          {[[t("Jami"), s.total], [t("Ochiq"), s.open], [t("Tuzatildi"), s.fixed], [t("O'rinsiz"), s.invalid], [t("Oxirgi 7 kun"), s.last_7d]].map(([l, v]) => (
            <Card key={l as string}><p className="text-xs text-muted">{l}</p><p className="text-2xl font-bold">{v}</p></Card>
          ))}
        </div>
      )}

      <Card className="mb-4">
        <h2 className="mb-3 font-semibold">{t("Eng ko'p uchrayotgan muammolar (90 kun)")}</h2>
        {summary.isLoading && <Spinner />}
        {s && s.groups.length === 0 && <Empty>{t("Hali murojaat yo'q")}</Empty>}
        {s && s.groups.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-muted">
                <th className="py-2 pr-3">{t("Muammo")}</th><th className="pr-3">{t("Ekran")}</th><th className="pr-3">{t("Platforma")}</th>
                <th className="pr-3 text-right">{t("Odamlar")}</th><th className="pr-3 text-right">{t("Murojaat")}</th><th className="text-right">{t("Ochiq")}</th>
              </tr></thead>
              <tbody>
                {s.groups.map((g, i) => {
                  const max = s.groups[0].people || 1;
                  return (
                    <tr key={i} className="border-t border-line">
                      <td className="py-2 pr-3 font-medium">
                        {CAT[g.category] ?? g.category}
                        <span className="mt-1 block h-1.5 rounded-full bg-primary/70" style={{ width: `${Math.max(8, (g.people / max) * 100)}%` }} />
                      </td>
                      <td className="pr-3 text-muted">{g.screen ?? "—"}</td>
                      <td className="pr-3">{PLATFORM[g.platform] ?? g.platform}</td>
                      <td className="pr-3 text-right font-semibold">{g.people}</td>
                      <td className="pr-3 text-right">{g.tickets}</td>
                      <td className="text-right">{g.open ? <Badge tone="red">{g.open}</Badge> : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="mb-3 flex flex-wrap gap-2">
        {(["", "new", "investigating", "fixed", "invalid", "closed"] as const).map((f) => (
          <button key={f || "all"} onClick={() => setFilter(f)}
            className={`rounded-full border px-3 py-1.5 text-sm ${filter === f ? "border-primary bg-primary text-white" : "border-line bg-white hover:border-primary"}`}>
            {f ? STATUS[f][0] : t("Hammasi")}
          </button>
        ))}
      </div>
      {list.isLoading && <Spinner />}
      {list.error && <ErrorNote error={list.error} />}
      {list.data && list.data.length === 0 && <Empty>{t("Murojaat yo'q")}</Empty>}
      <div className="space-y-2">
        {(list.data ?? []).map((x) => (
          <Card key={x.id}>
            <button className="flex w-full items-start gap-3 text-left" onClick={() => setOpenId(openId === x.id ? null : x.id)}>
              <LifeBuoy size={18} className="mt-0.5 shrink-0 text-muted" aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  <b className="text-ink">#{x.id}</b> {CAT[x.category] ?? x.category} · {PLATFORM[x.platform] ?? x.platform}
                  {x.screen && <> · {x.screen}</>} · {formatDate(x.created_at)} {formatTime(x.created_at)}
                </span>
                <span className={`mt-1 block text-sm ${openId === x.id ? "whitespace-pre-wrap" : "line-clamp-2"}`}>{x.message}</span>
              </span>
              <Badge tone={STATUS[x.status][1]}>{STATUS[x.status][0]}</Badge>
            </button>
            {openId === x.id && <TicketDetail x={x} onDone={refresh} />}
          </Card>
        ))}
      </div>
    </div>
  );
}

function TicketDetail({ x, onDone }: { x: Ticket; onDone: () => void }) {
  const [note, setNote] = useState(x.admin_note ?? "");
  const save = useMutation({
    mutationFn: (status: Status) => api(`/superadmin/support/tickets/${x.id}`, json("PATCH", { status, note: note.trim() || null })),
    onSuccess: onDone,
  });
  const row = (l: string, v: string | null) => v ? <p><span className="text-muted">{l}:</span> {v}</p> : null;
  return (
    <div className="mt-3 space-y-3 border-t border-line pt-3 text-sm">
      <div className="grid gap-1 sm:grid-cols-2">
        {row(t("Akkaunt"), x.who)}{row(t("Biznesdagi roli"), x.account)}
        {row(t("Bog'lanish telefoni"), x.contact)}{row(t("Versiya"), x.app_version)}{row(t("Qurilma"), x.device)}
      </div>
      {x.about_phone && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-amber-900">
          🔎 {t("Muammo boshqa akkaunt haqida")}: <b>{x.about_phone}</b> — {x.about_who}
        </p>
      )}
      <label className="block">{t("Foydalanuvchiga izoh (ixtiyoriy)")}
        <textarea className="mt-1 w-full rounded-lg border border-line px-3 py-2" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)}
          placeholder={t("Masalan: Ilovani yangilang — 1.0.4 versiyada tuzatildi")} />
      </label>
      <p className="text-xs text-muted">{t("«Tuzatildi» — foydalanuvchiga muammo bartaraf etilgani va uzr xabari boradi. «O'rinsiz» — «Iltimos, qaytadan tekshirib ko'ring» javobi boradi.")}</p>
      {save.error && <ErrorNote error={save.error} />}
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" disabled={save.isPending} onClick={() => save.mutate("investigating")}>{t("O'rganilmoqda")}</Button>
        <Button disabled={save.isPending} onClick={() => save.mutate("fixed")}>{t("Tuzatildi — uzr bilan xabar berish")}</Button>
        <Button variant="secondary" disabled={save.isPending} onClick={() => save.mutate("invalid")}>{t("O'rinsiz — qaytadan tekshirsin")}</Button>
        <Button variant="secondary" disabled={save.isPending} onClick={() => save.mutate("closed")}>{t("Yopish")}</Button>
      </div>
    </div>
  );
}
