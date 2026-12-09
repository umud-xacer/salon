// "Mijoz keldi" — mijoz ilovada "Keldim" bosganda server mutaxassis, qabulxona va direktorga yuboradi (sql/074).
// Panel har 20 soniyada tekshiradi: yangisi bo'lsa qisqa signal, brauzer bildirishnomasi va yashil kartochka.
// Kalendar va bronlar ro'yxati ham yangilanadi ("keldi" belgisi darhol ko'rinsin).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MapPin, X } from "lucide-react";
import { useEffect, useRef } from "react";

import { api } from "../api/client";
import { t } from "../i18n";

interface Notice {
  id: number;
  type: string;
  title: string;
  body: string | null;
  created_at: string;
}

const KEY = ["arrival-notices"];

function chime() {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    [0, 0.18].forEach((tx, i) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.frequency.value = i ? 990 : 660;
      g.gain.setValueAtTime(0.18, ctx.currentTime + tx);
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + tx + 0.2);
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + tx);
      o.stop(ctx.currentTime + tx + 0.25);
    });
  } catch {
    // ovozsiz davom etadi
  }
}

export function ArrivalNotices() {
  const queryClient = useQueryClient();
  const notices = useQuery({
    queryKey: KEY,
    queryFn: async () => (await api<Notice[]>("/notifications?unread=true&limit=50")).filter((n) => n.type === "client_arrived"),
    refetchInterval: 20_000,
    refetchIntervalInBackground: true,
  });
  const seen = useRef(new Set<number>());

  useEffect(() => {
    const fresh = (notices.data ?? []).filter((n) => !seen.current.has(n.id));
    if (fresh.length === 0) return;
    fresh.forEach((n) => seen.current.add(n.id));
    chime();
    void queryClient.invalidateQueries({ queryKey: ["calendar"] });
    void queryClient.invalidateQueries({ queryKey: ["appointments"] });
    if ("Notification" in window && Notification.permission === "granted") {
      fresh.forEach((n) => new Notification(n.title, { body: n.body ?? "", tag: `arrived-${n.id}` }));
    }
  }, [notices.data, queryClient]);

  const read = useMutation({
    mutationFn: (id: number) => api(`/notifications/${id}/read`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: KEY }),
  });

  const list = (notices.data ?? []).slice(0, 3);
  if (list.length === 0) return null;
  const more = (notices.data?.length ?? 0) - list.length;

  return (
    <div className="fixed top-3 right-3 z-[1100] flex w-[min(22rem,calc(100vw-1.5rem))] flex-col gap-2"
      role="region" aria-label={t("Mijoz keldi")} aria-live="polite">
      {list.map((n) => (
        <div key={n.id} className="flex items-start gap-3 rounded-2xl border border-success/40 bg-white p-3 shadow-xl">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-success/10 text-success">
            <MapPin size={18} aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-success">{t(n.title)}</p>
            {n.body && <p className="text-sm break-words text-ink">{n.body}</p>}
          </div>
          <button type="button" onClick={() => read.mutate(n.id)} aria-label={t("Yopish")}
            className="-m-1 rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink">
            <X size={16} aria-hidden />
          </button>
        </div>
      ))}
      {more > 0 && <p className="text-right text-xs text-muted">{t("Yana {a} ta", { a: more })}</p>}
    </div>
  );
}
