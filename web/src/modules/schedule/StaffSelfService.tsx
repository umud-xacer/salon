// Xodim o'ziga bron qo'shadi: hozirdan ("Hozir") yoki bo'sh vaqtga (TZ 2026-12-12, sql/085). To'lov tugmasi
// muassasada Administrator bor-yo'qligiga moslashadi (2026-11-15): bor bo'lsa to'lovni faqat u qabul qiladi.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { useState, type FormEvent } from "react";

import { api, ApiError, json } from "../../api/client";
import type { Membership, Slot, WalkInOption } from "../../api/types";
import { formatDate, formatDuration, formatMoney, formatTime, normalizePhone, todayIso } from "../../components/format";
import { Modal } from "../../components/Modal";
import { Button, Card, Empty, ErrorNote, inputClass, PageTitle, Spinner } from "../../components/ui";
import { PaymentPanel } from "../finance/PaymentPanel";
import { useVocab } from "../vocab";

import { t } from "../../i18n";

type MyService = { service_id: number; name: string; duration_min: number; custom_duration: number | null; price: number };
type MyClient = { client_id: number; full_name: string; phone: string | null; visits: number; last_visit: string | null; next_visit: string | null };

const MY_CLIENTS: Record<string, string> = { clinic: "Bemorlarim", pharmacy: "Xaridorlarim" };

export const canBookSelf = (m: Membership) => m.permissions.includes("appointments.manage_own");
export const canTakePayment = (m: Membership) => m.permissions.includes("payments.accept_own");

/** Administrator bor bo'lsa — to'lovni kim olishini tushuntiradi */
export function ReceptionNotice({ membership }: { membership: Membership }) {
  const v = useVocab();
  if (!membership.has_reception) return null;
  return (
    <p className="mb-3 flex items-start gap-2 rounded-lg bg-page px-3 py-2 text-sm text-muted">
      <Info size={16} aria-hidden className="mt-0.5 shrink-0" />
      {canBookSelf(membership)
        ? t("O'zingizga bron qo'sha olasiz. To'lovni {a} qabul qiladi.", { a: v.receptionOne.toLowerCase() })
        : t("Bu muassasada {a} ishlaydi: yangi bronlar va to'lovlarni u qabul qiladi. Siz o'z jadvalingiz, bronlaringiz va mijozlaringizni ko'rasiz.",
            { a: v.receptionOne.toLowerCase() })}
    </p>
  );
}

/** Xodim o'ziga bron qo'shadi. "Hozir" — kelgan mijoz shu daqiqadan; "Vaqt tanlash" — bo'sh vaqtlardan biri */
export function SelfBookingDialog({ membership, onClose }: { membership: Membership; onClose: () => void }) {
  const v = useVocab();
  const b = membership.business_id;
  const queryClient = useQueryClient();
  const [now, setNow] = useState(true);
  const [picked, setPicked] = useState<number | null>(null);
  const [day, setDay] = useState(todayIso());
  const [slot, setSlot] = useState<Slot | null>(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");

  const services = useQuery({ queryKey: ["my-services", b], queryFn: () => api<MyService[]>(`/businesses/${b}/my-services`) });
  const service = services.data?.find((s) => s.service_id === picked) ?? services.data?.[0] ?? null;
  const serviceId = service?.service_id;
  const me = useQuery({
    queryKey: ["walk-in", b, serviceId, "me"],
    queryFn: async () => (await api<WalkInOption[]>(`/businesses/${b}/reception/walk-in?service_id=${serviceId}`))
      .find((o) => o.member_id === membership.member_id) ?? null,
    enabled: now && !!serviceId,
    refetchInterval: 20_000,
  });
  const slots = useQuery({
    queryKey: ["my-slots", b, serviceId, day],
    queryFn: () => api<{ slots: Slot[] }>(`/businesses/${b}/my-slots?service_id=${serviceId}&date=${day}`),
    enabled: !now && !!serviceId,
  });
  const create = useMutation({
    mutationFn: () => {
      const body = { member_id: membership.member_id, service_id: serviceId, client_name: name.trim(),
        client_phone: phone.trim() ? normalizePhone(phone) : null };
      return now ? api(`/businesses/${b}/reception/walk-in`, json("POST", body))
        : api(`/businesses/${b}/reception/appointments`, json("POST", { ...body, starts_at: slot!.starts_at }));
    },
    onSuccess: async () => {
      await Promise.all(["appointments", "my-clients", "my-slots", "walk-in"].map((k) =>
        queryClient.invalidateQueries({ queryKey: [k, b] })));
      onClose();
    },
    onError: (e) => {
      // Vaqt hozirgina band bo'ldi (qabulxona yoki ilovadagi mijoz): yangi holat ko'rsatiladi
      if (e instanceof ApiError && e.status === 409) {
        setSlot(null);
        void (now ? me : slots).refetch();
      }
    },
  });
  const ready = now ? !!me.data?.free && me.data.on_shift : !!slot;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) create.mutate();
  };

  return (
    <Modal title={t("Yangi bron")} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        {services.isPending && <Spinner />}
        {services.error && <ErrorNote error={services.error} />}
        {services.data?.length === 0 && <Empty>{t("Sizga hali xizmat biriktirilmagan. Direktorga murojaat qiling.")}</Empty>}
        {service && (
          <>
            <div className="grid grid-cols-2 rounded-lg border border-line bg-white p-0.5 text-sm" role="group" aria-label={t("Vaqt")}>
              {[true, false].map((n) => (
                <button key={String(n)} type="button" aria-pressed={now === n} onClick={() => { setNow(n); create.reset(); }}
                  className={`min-h-10 rounded-md px-3 ${now === n ? "bg-primary text-white" : "text-muted"}`}>
                  {n ? t("Hozir") : t("Vaqt tanlash")}
                </button>
              ))}
            </div>
            <label className="block text-sm">{t("Xizmat")}
              <select className={inputClass} value={service.service_id}
                onChange={(e) => { setPicked(Number(e.target.value)); setSlot(null); }}>
                {services.data!.map((s) => (
                  <option key={s.service_id} value={s.service_id}>
                    {s.name} · {formatDuration(s.custom_duration ?? s.duration_min)} · {formatMoney(s.price)}
                  </option>
                ))}
              </select>
            </label>

            {now ? (
              <div className="text-sm" role="status">
                {me.isPending && <Spinner />}
                {me.error && <ErrorNote error={me.error} />}
                {me.data === null && <p className="text-muted">{t("Siz hozir bronga yopiqsiz. Direktorga murojaat qiling.")}</p>}
                {me.data && (ready
                  ? <p className="rounded-lg bg-success/10 px-3 py-2 text-success">
                      {t("Siz bo'shsiz: bron hozir boshlanadi, {a} davom etadi", { a: formatDuration(me.data.duration_min) })}</p>
                  : <p className="rounded-lg bg-amber-50 px-3 py-2 text-amber-800">
                      {!me.data.free
                        ? (me.data.busy_until ? t("Bu xizmatga hozir vaqt yetmaydi: {a} gacha bandsiz", { a: formatTime(me.data.busy_until) }) : t("Band"))
                        : t("Hozir ish vaqtingiz emas yoki xizmat ish vaqti ichida tugamaydi")}</p>)}
              </div>
            ) : (
              <>
                <label className="block text-sm">{t("Sana")}
                  <input type="date" className={inputClass} required min={todayIso()} value={day}
                    onChange={(e) => { if (e.target.value) { setDay(e.target.value); setSlot(null); } }} />
                </label>
                <fieldset>
                  <legend className="text-sm">{t("Bo'sh vaqt")}</legend>
                  {slots.isPending && <Spinner />}
                  {slots.error && <ErrorNote error={slots.error} />}
                  {slots.data?.slots.length === 0 && <p className="mt-1 text-sm text-muted">{t("Bu kunga bo'sh vaqt yo'q")}</p>}
                  <div className="mt-1 grid max-h-48 grid-cols-4 gap-2 overflow-y-auto sm:grid-cols-6">
                    {slots.data?.slots.map((s) => (
                      <button key={s.starts_at} type="button" onClick={() => setSlot(s)} aria-pressed={slot?.starts_at === s.starts_at}
                        className={`min-h-10 rounded-lg border px-2 text-sm tabular-nums ${
                          slot?.starts_at === s.starts_at ? "border-primary bg-primary text-white" : "border-line bg-white hover:border-primary/60"}`}>
                        {s.time}
                      </button>
                    ))}
                  </div>
                </fieldset>
              </>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-sm">{t("{a} ismi", { a: v.clientOne })}
                <input className={inputClass} required data-autofocus minLength={2} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
              </label>
              <label className="block text-sm">{t("Telefon (ixtiyoriy)")}
                <input className={inputClass} type="tel" placeholder="90 123 45 67" value={phone} onChange={(e) => setPhone(e.target.value)} />
              </label>
            </div>
            {create.error && <ErrorNote error={create.error} />}
            <Button type="submit" className="w-full" disabled={!ready || create.isPending}>
              {now ? t("Hozir qabul qilish")
                : slot ? t("{a} ga bron qilish", { a: `${slot.time}–${formatTime(slot.ends_at)}` }) : t("Vaqtni tanlang")}
            </Button>
          </>
        )}
      </form>
    </Modal>
  );
}

/** Bron qatoridagi "To'lov" — faqat o'z mijozidan (qabulxonasiz rejim) */
export function SelfPaymentButton({ membership, appointmentId, status, confirmed }: {
  membership: Membership; appointmentId: number; status?: string; confirmed?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  // Yakunlangan, to'lovi tasdiqlanmagan bron — asosiy tugma "To'lov qabul qilindi" (TZ 2026-12-11)
  const awaiting = status === "completed" && !confirmed;
  return (
    <>
      {status === "completed" && confirmed
        ? <Button variant="secondary" onClick={() => setOpen(true)}>{t("To'langan ✓")}</Button>
        : <Button variant={awaiting ? "primary" : "secondary"} onClick={() => setOpen(true)}>
            {awaiting ? t("To'lov qabul qilindi") : t("To'lov")}
          </Button>}
      {open && (
        <Modal title={t("To'lov")} onClose={() => setOpen(false)}>
          <PaymentPanel membership={membership} appointmentId={appointmentId}
            onPaid={() => void queryClient.invalidateQueries({ queryKey: ["appointments", membership.business_id] })} />
        </Modal>
      )}
    </>
  );
}

/** "Mijozlarim": xodimning o'z bronlaridagi mijozlar */
export function MyClientsPage({ membership }: { membership: Membership }) {
  const v = useVocab();
  const b = membership.business_id;
  const query = useQuery({ queryKey: ["my-clients", b], queryFn: () => api<MyClient[]>(`/businesses/${b}/my-clients`) });
  return (
    <>
      <PageTitle title={t(MY_CLIENTS[membership.business_kind] ?? "Mijozlarim")} hint={t("Sizga yozilgan va sizda bo'lgan {a}", { a: v.clients.toLowerCase() })} />
      <Card>
        {query.isPending && <Spinner />}
        {query.error && <ErrorNote error={query.error} />}
        {query.data?.length === 0 && <Empty>{t("Hali mijoz yo'q")}</Empty>}
        <ul className="divide-y divide-line">
          {query.data?.map((c) => (
            <li key={c.client_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 text-sm">
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{c.full_name || t("Ismi kiritilmagan")}</span>
                {c.phone && <a className="text-primary" href={`tel:${c.phone}`}>{c.phone}</a>}
              </span>
              <span className="text-muted">
                {t("Tashriflar: {a}", { a: c.visits })}
                {c.last_visit ? ` · ${t("oxirgisi {a}", { a: formatDate(c.last_visit) })}` : ""}
              </span>
              {c.next_visit && <span className="text-primary">{t("Keyingi: {a}", { a: formatDate(c.next_visit) })}</span>}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
