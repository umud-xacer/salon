// "Hozir" broni uchun mutaxassis holati matni — qabulxona (WalkInDialog) va xodim (StaffSelfService) oynalarida bir xil.
// mobile/app/staff-booking.tsx dagi qoida bilan mos tutilsin.
import type { WalkInOption } from "../../api/types";
import { formatDate, formatTime } from "../../components/format";
import { t } from "../../i18n";

/** Boshqa kungacha band (ta'til) — sana ham ko'rinsin: "18:00 gacha" degan yozuv bugunni anglatadi */
const when = (iso: string) => (formatDate(iso) === formatDate(new Date().toISOString()) ? formatTime(iso) : `${formatDate(iso)} ${formatTime(iso)}`);
/** Hozir bo'sh, lekin xizmat tugashidan oldin bandligi boshlanadi */
const later = (o: WalkInOption) => !!o.busy_from && new Date(o.busy_from).getTime() > Date.now();

export function busyLabel(o: WalkInOption): string {
  if (!o.busy_until) return o.room_free ? t("Band") : t("Bo'sh xona yo'q");
  return later(o) ? t("{a} dan band", { a: when(o.busy_from!) }) : t("Band, {a} gacha", { a: when(o.busy_until) });
}

export function myBusyText(o: WalkInOption): string {
  if (!o.busy_until) return o.room_free ? t("Band") : t("Bu xizmat uchun hozir bo'sh xona yoki kreslo yo'q");
  return later(o) ? t("Bu xizmatga vaqt yetmaydi: {a} dan bandsiz", { a: when(o.busy_from!) })
    : t("Siz {a} gacha bandsiz", { a: when(o.busy_until) });
}

/** Hech kimga yozib bo'lmasa — sababi ("hamma band" faqat haqiqatan shunday bo'lsa) */
export function nobodyLabel(all: WalkInOption[]): string {
  if (all.some((o) => o.free)) return t("Ish vaqtida bo'sh mutaxassis yo'q");
  if (all.some((o) => !o.busy_until && !o.room_free)) return t("Bo'sh xona yo'q");
  return all.every((o) => !later(o)) ? t("Hozir hamma band") : t("Bu xizmatga hech kimning vaqti yetmaydi");
}
