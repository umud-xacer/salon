// "Internet aloqasi yo'q" paneli (TZ 2026-12-15). Pastda turadi: kompyuterda chap menyudan o'ngda ixcham karta,
// telefonda to'liq enli qator. Ko'ringan paytda sahifa pastiga shuncha joy qo'shiladi — tugmalar ostida qolmaydi.
// Aloqa tiklansa — qisqa yashil "Aloqa tiklandi", panel yo'qoladi, ochiq sahifa ma'lumotlari yangilanadi (main.tsx).
import { CloudOff, CloudCheck, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { checkNow, useConnection } from "../api/connection";
import { t } from "../i18n";

const RESTORED_MS = 2200;

export function OfflineBanner() {
  const conn = useConnection();
  const [restored, setRestored] = useState(false);
  const [still, setStill] = useState(false);

  useEffect(() => {
    if (!conn.restoredAt) return;
    setRestored(true);
    setStill(false);
    const timer = window.setTimeout(() => setRestored(false), RESTORED_MS);
    return () => window.clearTimeout(timer);
  }, [conn.restoredAt]);
  useEffect(() => {
    if (!still) return;
    const timer = window.setTimeout(() => setStill(false), 2500);
    return () => window.clearTimeout(timer);
  }, [still]);

  const visible = conn.offline || restored;
  // Sahifa oxiri panel ostida qolmasin
  useEffect(() => {
    document.body.style.paddingBottom = visible ? "76px" : "";
    return () => { document.body.style.paddingBottom = ""; };
  }, [visible]);

  if (!visible) return null;
  const offline = conn.offline;
  const retry = async () => {
    setStill(false);
    if (!(await checkNow())) setStill(true);
  };

  return (
    <div role="status" aria-live="polite"
         className="pointer-events-none fixed inset-x-0 bottom-0 z-[60] flex justify-center md:bottom-4 md:left-60 md:px-4">
      <div className={`pointer-events-auto flex w-full items-center gap-3 px-4 py-3 text-white shadow-lg md:w-auto md:min-w-[420px] md:max-w-xl md:rounded-2xl ${
        offline ? "bg-ink" : "bg-success"}`}
           style={{ paddingBottom: "max(0.75rem, env(safe-area-inset-bottom))" }}>
        <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-white/15">
          {offline ? <CloudOff size={18} aria-hidden /> : <CloudCheck size={18} aria-hidden />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold">{offline ? t("Internet aloqasi yo'q") : t("Aloqa tiklandi")}</p>
          {offline && (
            <p className="text-xs text-white/75">
              {still ? t("Hali aloqa yo'q. Internetni tekshiring.") : t("Aloqa tiklanishi bilan ma'lumotlar o'zi yangilanadi")}
            </p>
          )}
        </div>
        {offline && (
          <button type="button" onClick={() => { void retry(); }} disabled={conn.checking}
                  className="inline-flex h-9 min-w-[7.5rem] shrink-0 items-center justify-center rounded-full border border-white/70 px-4 text-sm font-semibold hover:bg-white/10 disabled:opacity-70">
            {conn.checking ? <Loader2 size={16} className="animate-spin" aria-label={t("Tekshirilmoqda")} /> : t("Qayta urinish")}
          </button>
        )}
      </div>
    </div>
  );
}
