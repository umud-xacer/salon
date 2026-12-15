// Aloqa holati (TZ 2026-12-15 "Internet uzilganda zamonaviy oflayn ko'rinish").
// Brauzerning online/offline hodisalari + API so'rovlarining o'zi: so'rov tarmoq xatosi bilan tugasa — "aloqa yo'q",
// serverdan har qanday javob kelsa — "aloqa bor" (brauzer "online" desa ham server yetib bo'lmasligi mumkin).
// Aloqa yo'q paytda server tekshiriladi (3 s dan 15 s gacha sekinlashadi). Tiklanganda ochiq sahifa ma'lumotlari
// yangilanadi (main.tsx: onReconnect -> faol so'rovlar qayta olinadi).
import { useEffect, useState } from "react";

export type Connection = { offline: boolean; checking: boolean; restoredAt: number | null };

const PROBE_URL = "/api/v1/catalog/app-info";
const PROBE_TIMEOUT_MS = 6000;
const MAX_DELAY_MS = 15000;

let state: Connection = { offline: typeof navigator !== "undefined" && navigator.onLine === false, checking: false, restoredAt: null };
let timer: number | null = null;
let delay = 3000;
const listeners = new Set<(c: Connection) => void>();
const reconnects = new Set<() => void>();

function set(next: Partial<Connection>) {
  state = { ...state, ...next };
  listeners.forEach((f) => f(state));
}

export function reportNetworkError() {
  if (state.offline) return;
  delay = 3000;
  set({ offline: true, restoredAt: null });
  schedule();
}

export function reportReachable() {
  if (!state.offline) return;
  if (timer) window.clearTimeout(timer);
  timer = null;
  set({ offline: false, checking: false, restoredAt: Date.now() });
  reconnects.forEach((f) => {
    try { f(); } catch { /* bitta xato boshqalarini to'xtatmasin */ }
  });
}

function schedule() {
  if (timer) window.clearTimeout(timer);
  timer = window.setTimeout(async () => {
    timer = null;
    if (document.visibilityState === "visible") await checkNow();
    if (state.offline) {
      delay = Math.min(Math.round(delay * 1.6), MAX_DELAY_MS);
      schedule();
    }
  }, delay);
}

/** Hozir tekshirish ("Qayta urinish" ham shu). true — aloqa bor */
export async function checkNow(): Promise<boolean> {
  if (state.checking) return !state.offline;
  set({ checking: true });
  const ctrl = new AbortController();
  const stop = window.setTimeout(() => ctrl.abort(), PROBE_TIMEOUT_MS);
  try {
    await fetch(PROBE_URL, { cache: "no-store", signal: ctrl.signal });
    set({ checking: false });
    reportReachable();
    return true;
  } catch {
    set({ checking: false });
    return false;
  } finally {
    window.clearTimeout(stop);
  }
}

export function onReconnect(cb: () => void): () => void {
  reconnects.add(cb);
  return () => { reconnects.delete(cb); };
}

export function useConnection(): Connection {
  const [c, setC] = useState(state);
  useEffect(() => {
    listeners.add(setC);
    setC(state);
    return () => { listeners.delete(setC); };
  }, []);
  return c;
}

if (typeof window !== "undefined") {
  window.addEventListener("offline", () => reportNetworkError());
  window.addEventListener("online", () => { void checkNow(); });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && state.offline) void checkNow();
  });
  if (state.offline) schedule();
}
