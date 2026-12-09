import { useQuery } from "@tanstack/react-query";

import { api } from "../api/client";
import { t } from "../i18n";
import { addDays, mondayOf, todayIso, WEEKDAYS, weekdayOf } from "./format";

/** Haftalik sana qatori: faol bron bor kunlar tagida nuqta (bekor qilingan/kelmagan hisobga olinmaydi).
 *  Oddiy xodimga server (RLS) faqat o'z bronlarini beradi — nuqta ham faqat o'ziniki bo'yicha.
 *  queryKey prefiksi (masalan ["calendar", b]) mavjud invalidatsiyalar bilan birga yangilanishi uchun. */
export function DayStrip({ businessId, day, onPick, memberId, keyPrefix }: {
  businessId: number;
  day: string;
  onPick: (day: string) => void;
  memberId?: number | null;
  keyPrefix: string;
}) {
  const start = mondayOf(day);
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const member = memberId ? `&member_id=${memberId}` : "";
  const marks = useQuery({
    queryKey: [keyPrefix, businessId, "days", start, memberId ?? null],
    queryFn: () => api<{ day: string; count: number }[]>(`/businesses/${businessId}/appointments/days?start=${start}&days=7${member}`),
    refetchInterval: 45_000,
    placeholderData: (previous) => previous,
  });
  const count = (d: string) => marks.data?.find((x) => x.day === d)?.count ?? 0;
  const today = todayIso();

  return (
    <div className="mb-3 grid grid-cols-7 gap-1 sm:max-w-md" role="tablist" aria-label={t("Sana")}>
      {days.map((d) => {
        const on = d === day;
        const n = count(d);
        return (
          <button
            key={d}
            role="tab"
            aria-selected={on}
            title={n ? t("{n} ta bron", { n }) : t("Bron yo'q")}
            onClick={() => onPick(d)}
            className={`flex flex-col items-center rounded-lg border py-1.5 text-xs leading-tight ${
              on ? "border-primary bg-primary text-white" : "border-line bg-white text-ink hover:bg-page"
            }`}
          >
            <span className={on ? "text-white/80" : "text-muted"}>
              {d === today ? t("Bugun") : WEEKDAYS[weekdayOf(d)].slice(0, 2)}
            </span>
            <span className="text-sm font-semibold tabular-nums">{Number(d.slice(8))}</span>
            <span
              aria-hidden
              className={`mt-0.5 h-1.5 w-1.5 rounded-full ${n ? (on ? "bg-white" : "bg-primary") : "bg-transparent"}`}
            />
            <span className="sr-only">{n ? t("{n} ta bron", { n }) : t("Bron yo'q")}</span>
          </button>
        );
      })}
    </div>
  );
}
