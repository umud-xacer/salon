// Aloqa holati (TZ 2026-12-15 "Internet uzilganda zamonaviy oflayn ko'rinish").
//
// Ilovada tarmoqni kuzatuvchi native modul yo'q (yangi modul faqat yangi APK bilan keladi, OTA bilan emas), shuning
// uchun holatni ilovaning o'z so'rovlari aniqlaydi: so'rov tarmoq xatosi bilan tugasa — "aloqa yo'q", serverdan har
// qanday javob kelsa — "aloqa bor". Aloqa yo'q paytda server o'zi tekshiriladi (3 s dan boshlab, 15 s gacha
// sekinlashadi; ilova fonda bo'lsa tekshirilmaydi). Tiklanganda ochiq ekran ma'lumotini yangilaydi (useOnReconnect).
import { useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useIsFocused } from 'expo-router';

export type Connection = { offline: boolean; checking: boolean; restoredAt: number | null };

let state: Connection = { offline: false, checking: false, restoredAt: null };
let probeUrl = '';
let timer: ReturnType<typeof setTimeout> | null = null;
let delay = 3000;
const listeners = new Set<(c: Connection) => void>();
const reconnects = new Set<() => void>();

const PROBE_TIMEOUT_MS = 6000;
const MAX_DELAY_MS = 15000;

function set(next: Partial<Connection>) {
  state = { ...state, ...next };
  listeners.forEach((f) => f(state));
}

/** api.ts chaqiradi: tekshiruv uchun ochiq, yengil manzil */
export function configureProbe(url: string) {
  probeUrl = url;
}

export const isOffline = () => state.offline;

/** So'rov tarmoq xatosi bilan tugadi (internet yo'q yoki server yetib bo'lmaydi) */
export function reportNetworkError() {
  if (state.offline) return;
  delay = 3000;
  set({ offline: true, restoredAt: null });
  schedule();
}

/** Serverdan javob keldi (xato javob ham — demak aloqa bor) */
export function reportReachable() {
  if (!state.offline) return;
  if (timer) clearTimeout(timer);
  timer = null;
  set({ offline: false, checking: false, restoredAt: Date.now() });
  reconnects.forEach((f) => {
    try { f(); } catch { /* bitta ekran xatosi boshqalarini to'xtatmasin */ }
  });
}

function schedule() {
  if (timer) clearTimeout(timer);
  timer = setTimeout(async () => {
    timer = null;
    if (AppState.currentState === 'active') await checkNow();
    if (state.offline) {
      delay = Math.min(Math.round(delay * 1.6), MAX_DELAY_MS);
      schedule();
    }
  }, delay);
}

/** Hozir tekshirish ("Qayta urinish" tugmasi ham shu). true — aloqa bor */
export async function checkNow(): Promise<boolean> {
  if (!probeUrl || state.checking) return !state.offline;
  set({ checking: true });
  const ctrl = new AbortController();
  const stop = setTimeout(() => ctrl.abort(), PROBE_TIMEOUT_MS);
  try {
    await fetch(probeUrl, { signal: ctrl.signal, headers: { 'X-Chronix-Client': 'mobile' } });
    set({ checking: false });
    reportReachable();
    return true;
  } catch {
    set({ checking: false });
    return false;
  } finally {
    clearTimeout(stop);
  }
}

// Ilovaga qaytganda — kutmasdan tekshiradi
AppState.addEventListener('change', (s) => {
  if (s === 'active' && state.offline) void checkNow();
});

/** Hookdan tashqarida: aloqa tiklanganda cb (masalan, sessiyani serverdan qayta o'qish) */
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

/** Aloqa tiklanganda ekran ochiq bo'lsa — cb chaqiriladi (ma'lumotni qayta yuklash uchun) */
export function useOnReconnect(cb: () => void) {
  const focused = useIsFocused();
  const ref = useRef(cb);
  ref.current = cb;
  const focusedRef = useRef(focused);
  focusedRef.current = focused;
  useEffect(() => {
    const f = () => { if (focusedRef.current) ref.current(); };
    reconnects.add(f);
    return () => { reconnects.delete(f); };
  }, []);
}
