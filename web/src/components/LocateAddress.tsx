// Ro'yxatdan o'tish, "Muassasa haqida": qurilma joylashuvi -> viloyat, tuman va ko'cha (server orqali OpenStreetMap).
// Faqat yordamchi: ruxsat berilmasa yoki xizmat ishlamasa xabar chiqadi, maydonlar doim qo'lda to'ldirilaveradi.
import { LocateFixed } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";
import { signupAddress } from "../api/onboarding";
import { t } from "../i18n";

export interface PlaceFields { region: string; city: string; address: string }

const ROUGH_METERS = 1000;      // kompyuterda GPS yo'q — joy Wi-Fi/IP bo'yicha taxminiy chiqadi

const position = () => new Promise<GeolocationPosition>((resolve, reject) =>
  navigator.geolocation.getCurrentPosition(resolve, reject, { enableHighAccuracy: true, timeout: 12_000, maximumAge: 0 }));

function gpsError(e: unknown): string {
  const code = (e as GeolocationPositionError | null)?.code;
  if (code === 1) return t("Joylashuvga ruxsat berilmadi. Brauzer sozlamasidan ruxsat bering yoki manzilni qo'lda yozing.");
  if (code === 3) return t("Joylashuvni aniqlash cho'zilib ketdi. Qayta urinib ko'ring yoki manzilni qo'lda yozing.");
  return t("Joylashuv aniqlanmadi. Qurilmada lokatsiya yoqilganini tekshiring yoki manzilni qo'lda yozing.");
}

function serviceError(e: unknown): string {
  if (e instanceof ApiError && e.status === 422) return t("Joylashuvingiz O'zbekiston hududidan tashqarida. Manzilni qo'lda yozing.");
  if (e instanceof ApiError && e.status === 401) return e.message;      // ro'yxatdan o'tish muddati tugagan
  return t("Manzil xizmati javob bermadi, qo'lda to'ldiring");
}

export function LocateAddress({ token, value, onFill }: {
  token: string; value: PlaceFields; onFill: (next: PlaceFields) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const [suggestion, setSuggestion] = useState<string | null>(null);
  const latest = useRef(value);
  latest.current = value;
  const auto = useRef<string | null>(null);      // oxirgi avtomatik yozilgan manzil: uni almashtirish mumkin
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const fail = (text: string) => setNote({ text, bad: true });

  async function locate() {
    setSuggestion(null);
    if (!navigator.geolocation) {
      fail(t("Brauzer joylashuvni qo'llab-quvvatlamaydi"));
      return;
    }
    const before = latest.current;
    setBusy(true);
    setNote({ text: t("Joylashuvingiz aniqlanmoqda..."), bad: false });
    try {
      let pos: GeolocationPosition;
      try {
        pos = await position();
      } catch (e) {
        if (alive.current) fail(gpsError(e));
        return;
      }
      if (!alive.current) return;
      setNote({ text: t("Manzil aniqlanmoqda..."), bad: false });
      let found;
      try {
        found = await signupAddress(token, pos.coords.latitude, pos.coords.longitude);
      } catch (e) {
        if (alive.current) fail(serviceError(e));
        return;
      }
      if (!alive.current) return;
      const now = latest.current;
      const next = { ...now };
      // Kutish paytida foydalanuvchi o'zi tanlagan bo'lsa — uning tanlovi ustun, ko'cha ham faqat taklif qilinadi
      const picked = now.region !== before.region || now.city !== before.city;
      let offered = false;
      if (found.region && !picked) {
        if (found.region !== now.region) next.city = "";
        next.region = found.region;
        if (found.district) next.city = found.district;
      }
      if (found.address && found.address !== now.address.trim()) {
        // Qo'lda yozilgan manzil jimgina o'chmaydi — taklif qilinadi
        if (picked || (now.address.trim() && now.address !== auto.current)) {
          setSuggestion(found.address);
          offered = true;
        } else {
          next.address = found.address;
          auto.current = found.address;
        }
      }
      onFill(next);
      if (!found.address && !found.region) fail(t("Bu joy uchun manzil topilmadi, qo'lda to'ldiring"));
      else if (pos.coords.accuracy > ROUGH_METERS) {
        setNote({ text: t("Joylashuv taxminiy aniqlandi — viloyat, tuman va manzilni tekshiring."), bad: true });
      } else if (!found.region) fail(t("Viloyat aniqlanmadi, ro'yxatdan tanlang"));
      else if (offered) setNote(null);
      else setNote({ text: t("Manzil to'ldirildi. Tekshiring, kerak bo'lsa uy raqamini qo'shing."), bad: false });
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <div className="!mt-2 space-y-2">
      <button type="button" onClick={() => void locate()} disabled={busy}
        className="flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-blue-200 bg-blue-50 px-4 py-2 text-sm font-semibold text-blue-700 transition hover:bg-blue-100 disabled:opacity-60">
        <LocateFixed size={17} className={`shrink-0 ${busy ? "animate-pulse" : ""}`} aria-hidden />
        {busy ? t("Aniqlanmoqda...") : t("Joriy manzilni aniqlash")}
      </button>
      {note && <p role="status" className={`text-[13px] ${note.bad ? "text-amber-700" : "text-slate-500"}`}>{note.text}</p>}
      {suggestion && (
        <p className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-100 px-3 py-2 text-sm text-slate-700">
          <span className="min-w-0 flex-1 break-words">{t("Aniqlangan manzil: {a}", { a: suggestion })}</span>
          <button type="button" className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-[13px] font-medium hover:bg-slate-50"
            onClick={() => {
              auto.current = suggestion;
              onFill({ ...latest.current, address: suggestion });
              setSuggestion(null);
            }}>
            {t("Shuni qo'yish")}
          </button>
        </p>
      )}
    </div>
  );
}
