import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Send } from "lucide-react";
import { useState } from "react";

import { api } from "../api/client";
import { t } from "../i18n";
import { Modal } from "./Modal";
import { Button, ErrorNote } from "./ui";

/** off — ulanmagan; ok — raqam mos; unverified — ilgari raqamsiz ulangan; mismatch — boshqa raqamli Telegram (sql/082) */
interface TelegramStatus {
  linked: boolean;
  available: boolean;
  status: "off" | "ok" | "unverified" | "mismatch";
  phone: string;                     // profil raqami: Telegram shu raqamda bo'lishi kerak
  telegram_phone: string | null;     // mos kelmagan raqam (yashirilgan)
}

/** Xodim o'z Telegram'ini ulaydi: yangi bron xabari telefon ekrani o'chiq bo'lsa ham keladi (sql/078).
 *  Bot raqamni so'raydi — profil raqami bilan mos kelsagina ulanadi (TZ 2026-12-12). Mos kelmasa shu yerda ogohlantirish. */
export function TelegramLinkButton({ className }: { className: string }) {
  const [open, setOpen] = useState(false);
  const status = useQuery({
    queryKey: ["me-telegram"],
    queryFn: () => api<TelegramStatus>("/me/telegram"),
    refetchOnWindowFocus: true,
    refetchInterval: open ? 4000 : false,        // bot'da tasdiqlangach oyna o'zi yangilanadi
  });
  const s = status.data;
  if (!s?.available) return null;
  const wrong = s.status !== "ok" && s.telegram_phone !== null;
  const warn = wrong || s.status === "unverified";
  const Icon = warn ? AlertTriangle : s.status === "ok" ? Check : Send;

  return (
    <>
      <button onClick={() => setOpen(true)} className={className}
        title={t("Yangi bron xabarlari Telegram'ga ham kelsin — telefon ekrani o'chiq bo'lsa ham")}>
        <Icon size={18} className={`shrink-0 ${warn ? "text-amber-300" : ""}`} aria-hidden />
        {/* Uzun matn ikki qatorga tushsa ham menyudagi boshqa bandlar kabi chapdan tursin */}
        <span className={`text-left ${warn ? "text-amber-200" : ""}`}>
          {wrong ? t("Telegram: raqam mos emas") : s.status === "unverified" ? t("Telegram: raqamni tasdiqlang")
            : s.status === "ok" ? t("Telegram ulangan") : t("Bron xabarlari — Telegram'ga ulash")}
        </span>
      </button>
      {open && <TelegramDialog s={s} wrong={wrong} onClose={() => setOpen(false)} />}
    </>
  );
}

function TelegramDialog({ s, wrong, onClose }: { s: TelegramStatus; wrong: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      await queryClient.invalidateQueries({ queryKey: ["me-telegram"] });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const link = () => {
    const tab = window.open("", "_blank");         // brauzer bloklamasin: oyna bosish paytida ochiladi
    void run(async () => {
      try {
        const { url } = await api<{ url: string }>("/me/telegram-link", { method: "POST" });
        if (tab) tab.location.href = url; else window.location.href = url;
      } catch (e) {
        tab?.close();
        throw e;
      }
    });
  };
  const unlink = () => void run(() => api("/me/telegram", { method: "DELETE" }));

  return (
    <Modal title={t("Telegram xabarlari")} onClose={onClose}>
      <div className="space-y-4 text-sm">
        {s.status === "ok" && (
          <p className="flex gap-2 rounded-lg bg-green-50 px-3 py-2 text-green-800">
            <Check size={18} className="shrink-0" aria-hidden />
            {t("Telegram ulangan va raqam tasdiqlangan: {a}. Bron xabarlari shu Telegram'ga keladi.", { a: s.phone })}
          </p>
        )}
        {wrong && (
          <div role="alert" className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-amber-900">
            <AlertTriangle size={18} className="mt-0.5 shrink-0" aria-hidden />
            <div className="min-w-0 space-y-1">
              <p className="font-semibold">
                {s.status === "mismatch" ? t("Boshqa raqamli Telegram ulangan") : t("Telegram ulanmadi: raqamlar mos kelmadi")}
              </p>
              <p>{t("Telegram raqami: {a}", { a: s.telegram_phone ?? "" })}</p>
              <p>{t("Chronix profilidagi raqam: {a}", { a: s.phone })}</p>
              {s.status === "mismatch" && <p>{t("Bron xabarlari hozir o'sha boshqa Telegram'ga ketyapti.")}</p>}
            </div>
          </div>
        )}
        {s.status === "unverified" && (
          <p role="alert" className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-amber-900">
            <AlertTriangle size={18} className="mt-0.5 shrink-0" aria-hidden />
            {t("Telegram ulangan, lekin raqami tekshirilmagan. Xabarlar boshqa Telegram'ga ketmasligi uchun raqamni bir marta tasdiqlang.")}
          </p>
        )}
        {s.status !== "ok" && (
          <ol className="list-decimal space-y-1 pl-5">
            <li>{t("Telegram'da {a} raqamli akkauntga o'ting.", { a: s.phone })}</li>
            <li>{t("Pastdagi tugmani bosing va bot'da «Start» ni bosing.")}</li>
            <li>{t("Bot'da «📱 Raqamni yuborish» tugmasi bilan raqamni tasdiqlang.")}</li>
          </ol>
        )}
        {error !== null && <ErrorNote error={error} />}
        <div className="flex flex-wrap gap-2">
          {s.status !== "ok" && (
            <Button disabled={busy} onClick={link}>
              {s.status === "unverified" ? t("Raqamni tasdiqlash") : wrong ? t("Qayta ulash") : t("Telegram'ni ulash")}
            </Button>
          )}
          {s.status !== "off" && <Button variant="secondary" disabled={busy} onClick={unlink}>{t("Telegram'ni uzish")}</Button>}
        </div>
      </div>
    </Modal>
  );
}
