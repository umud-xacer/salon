import { useQuery } from "@tanstack/react-query";
import { Check, Send } from "lucide-react";
import { useState } from "react";

import { api } from "../api/client";
import { t } from "../i18n";

/** Xodim o'z Telegram'ini ulaydi: yangi bron xabari telefon ekrani o'chiq bo'lsa ham keladi (sql/078, TZ 2026-12-11).
 *  Bir martalik havola bot'ni ochadi — "Start" bosilsa ulandi. Panelga qaytganda holat yangilanadi. */
export function TelegramLinkButton({ className }: { className: string }) {
  const status = useQuery({
    queryKey: ["me-telegram"],
    queryFn: () => api<{ linked: boolean; available: boolean }>("/me/telegram"),
    refetchOnWindowFocus: true,
  });
  const [busy, setBusy] = useState(false);
  if (!status.data?.available) return null;
  const linked = status.data.linked;

  const link = async () => {
    setBusy(true);
    const tab = window.open("", "_blank");         // brauzer bloklamasin: oyna bosish paytida ochiladi
    try {
      const { url } = await api<{ url: string }>("/me/telegram-link", { method: "POST" });
      if (tab) tab.location.href = url; else window.location.href = url;
    } catch {
      tab?.close();
    } finally {
      setBusy(false);
    }
  };

  return (
    <button onClick={() => void link()} disabled={busy} className={className}
      title={t("Yangi bron xabarlari Telegram'ga ham kelsin — telefon ekrani o'chiq bo'lsa ham")}>
      {linked ? <Check size={18} className="shrink-0" aria-hidden /> : <Send size={18} className="shrink-0" aria-hidden />}
      {/* Uzun matn ikki qatorga tushsa ham menyudagi boshqa bandlar kabi chapdan tursin */}
      <span className="text-left">{linked ? t("Telegram ulangan") : t("Bron xabarlari — Telegram'ga ulash")}</span>
    </button>
  );
}
