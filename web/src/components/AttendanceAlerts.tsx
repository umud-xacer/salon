// "Mijoz bilan bog'laning!" — mijoz bronni tasdiqlamasa, vaqtiga 20 daqiqa qolganda server yuboradi.
// Panel har 20 soniyada tekshiradi, yangisi bo'lsa ovoz bilan oyna chiqaradi: qo'ng'iroq, bronni bekor qilish, yopish.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, ChevronDown, Phone, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { api, ApiError, json } from "../api/client";
import { useVocab } from "../modules/vocab";
import { formatTime } from "./format";
import { Button } from "./ui";

import { t } from "../i18n";
interface Alert {
  id: number;
  type: string;
  title: string;
  body: string | null;
  data: { appointment_id: number; client_name?: string; starts_at?: string; master?: string } | null;
  created_at: string;
}

const KEY = ["attendance-alerts"];

// Qisqa signal (brauzer ruxsat bermasa — jim)
function beep() {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    [0, 0.35, 0.7].forEach((tx) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.frequency.value = 880;
      g.gain.setValueAtTime(0.25, ctx.currentTime + tx);
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + tx + 0.25);
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + tx);
      o.stop(ctx.currentTime + tx + 0.3);
    });
  } catch {
    // ovozsiz davom etadi
  }
}

export function AttendanceAlerts() {
  const alerts = useQuery({
    queryKey: KEY,
    queryFn: async () => (await api<Alert[]>("/notifications?unread=true&limit=50")).filter((n) => n.type === "attendance_alert"),
    refetchInterval: 60_000,        // ogohlantirish 20 daqiqalik oyna uchun — daqiqada bir marta yetarli
    refetchIntervalInBackground: true,
  });
  const seen = useRef(new Set<number>());

  useEffect(() => {
    const fresh = (alerts.data ?? []).filter((a) => !seen.current.has(a.id));
    if (fresh.length === 0) return;
    fresh.forEach((a) => seen.current.add(a.id));
    beep();
    if ("Notification" in window && Notification.permission === "granted") {
      fresh.forEach((a) => new Notification(a.title, { body: a.body ?? "", tag: `alert-${a.id}` }));
    }
  }, [alerts.data]);

  const list = alerts.data ?? [];
  const wide = useWide();
  const [open, setOpen] = useState(false);
  // Yangi ogohlantirish kelsa: kompyuterda bitta bo'lsa o'zi ochiq turadi; telefonda faqat ixcham tugma
  // (asosiy ekran, kalendar va menyu yopilib qolmasin) — bosilganda ro'yxat ochiladi
  useEffect(() => { if (list.length === 0) setOpen(false); }, [list.length]);
  if (list.length === 0) return null;

  const single = wide && list.length === 1;
  const pill = (
    <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
      className="ml-auto flex items-center gap-2 rounded-full border-2 border-danger bg-white py-2 pr-2 pl-3 text-sm font-semibold text-danger shadow-xl">
      <BellRing size={18} className="shrink-0 animate-pulse" aria-hidden />
      <span className="truncate">{list[0].title}</span>
      <span className="grid h-6 min-w-6 place-items-center rounded-full bg-danger px-1.5 text-xs text-white tabular-nums">{list.length}</span>
    </button>
  );

  return (
    <div className="attn-alerts fixed right-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-[1100] flex w-[min(24rem,calc(100vw-1.5rem))] flex-col items-stretch gap-2"
      role="region" aria-label={t("Ogohlantirishlar")} aria-live="assertive">
      {single ? <AlertCard alert={list[0]} /> : (
        <>
          {open && (
            <div className="flex max-h-[min(70dvh,36rem)] flex-col overflow-hidden rounded-2xl border border-line bg-page shadow-2xl">
              <div className="flex items-center justify-between gap-2 border-b border-line bg-white px-3 py-2">
                <p className="text-sm font-semibold">{t("{a} ta ogohlantirish", { a: list.length })}</p>
                <button type="button" onClick={() => setOpen(false)} aria-label={t("Ogohlantirishlarni yig'ish")}
                  className="-m-1 rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink">
                  <ChevronDown size={18} aria-hidden />
                </button>
              </div>
              <div className="flex flex-col gap-2 overflow-y-auto overscroll-contain p-2">
                {list.map((a) => <AlertCard key={a.id} alert={a} compact={!wide} />)}
              </div>
            </div>
          )}
          {pill}
        </>
      )}
    </div>
  );
}

/** Keng ekran (planshet/kompyuter) — 768px dan katta */
function useWide() {
  const q = "(min-width: 768px)";
  const [wide, setWide] = useState(() => typeof window !== "undefined" && window.matchMedia(q).matches);
  useEffect(() => {
    const m = window.matchMedia(q);
    const on = () => setWide(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return wide;
}

function AlertCard({ alert: a, compact = false }: { alert: Alert; compact?: boolean }) {
  const v = useVocab();
  const queryClient = useQueryClient();
  const [phone, setPhone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const appointmentId = a.data?.appointment_id;
  const close = useMutation({
    mutationFn: () => api(`/notifications/${a.id}/read`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: KEY }),
  });
  const cancel = useMutation({
    mutationFn: () => api(`/appointments/${appointmentId}/cancel`, json("POST", { reason: t("{a} bilan bog'lanib bo'lmadi", { a: v.clientOne }) })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["calendar"] });
      close.mutate();
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : t("Bekor qilib bo'lmadi")),
  });
  const showPhone = async () => {
    setError(null);
    try {
      const r = await api<{ phone: string }>(`/appointments/${appointmentId}/client-contact`);
      setPhone(r.phone);
    } catch (e) {
      // Mijoz shu orada tasdiqlagan yoki bron bekor bo'lgan
      setError(e instanceof ApiError && e.code === "network" ? t(e.message) : e instanceof ApiError ? t("Ogohlantirish yopilgan: {a} tasdiqlagan yoki bron o'zgargan", { a: v.clientOne.toLowerCase() }) : t("Xatolik"));
    }
  };

  return (
    <div role="alertdialog" aria-labelledby={`alert-${a.id}`}
      className={`rounded-xl border-2 border-danger bg-white text-sm ${compact ? "p-2.5 shadow" : "p-3 shadow-xl"}`}>
      <div className="flex items-start gap-2">
        <BellRing size={20} className="mt-0.5 shrink-0 animate-pulse text-danger" aria-hidden />
        <div className="min-w-0 flex-1">
          <p id={`alert-${a.id}`} className="font-semibold text-danger">{a.title}</p>
          <p className="mt-0.5 break-words">{a.body}</p>
          {(a.data?.master || a.data?.starts_at) && (
            <p className="mt-0.5 text-xs text-muted">
              {a.data?.starts_at && t("Bron: {a}", { a: formatTime(a.data.starts_at) })}{a.data?.master && ` · ${v.staffOne}: ${a.data.master}`}
            </p>
          )}
        </div>
        <button type="button" aria-label={t("Yopish")} onClick={() => close.mutate()} className="-m-1.5 rounded-lg p-1.5 text-muted hover:text-ink">
          <X size={18} />
        </button>
      </div>
      {phone && (
        <p className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-page px-3 py-2">
          <span className="font-mono tabular-nums select-all">{phone}</span>
          <a href={`tel:${phone}`} className="inline-flex items-center gap-1 rounded-lg bg-success px-3 py-1.5 font-medium text-white">
            <Phone size={15} aria-hidden />{" "}{t("Qo'ng'iroq qilish")}
          </a>
        </p>
      )}
      {error && <p className="mt-2 text-xs text-danger">{error}</p>}
      <div className={compact ? "mt-2 grid grid-cols-2 gap-2 [&>button]:min-h-10 [&>button]:px-2 [&>button]:text-[13px]" : "mt-2 flex flex-wrap gap-2"}>
        {!phone && (
          <Button className={`flex items-center justify-center gap-1 ${compact ? "col-span-2" : ""}`} onClick={() => void showPhone()} disabled={!appointmentId}>
            <Phone size={15} aria-hidden />{" "}{t("Qo'ng'iroq qilish")}
          </Button>
        )}
        <Button variant="danger" disabled={!appointmentId || cancel.isPending} onClick={() => cancel.mutate()}>
          {t("Bronni bekor qilish")}
        </Button>
        <Button variant="secondary" disabled={close.isPending} onClick={() => close.mutate()}>{t("Yopish")}</Button>
      </div>
      <p className={`mt-1.5 text-xs text-muted ${compact ? "hidden" : ""}`}>
        {t("Bekor qilinsa, vaqt boshqa {a} uchun darhol ochiladi. {b} kelmasa — kalendarda \"Kelmadi\" deb belgilang.", { a: v.clients.toLowerCase(), b: v.clientOne })}
      </p>
    </div>
  );
}
