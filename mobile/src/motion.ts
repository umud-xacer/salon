// Aqlli (adaptiv) animatsiya rejimi — TZ 2026-12-15.
//
//   full    — oddiy: qisqa (≈220 ms) opacity + translateY, faqat native driver;
//   lite    — yengil: faqat opacity, 140 ms, kaskad kechikishsiz. Avtomatik yoqiladi:
//             * kuchsiz Android (API < 28 — Android 8 va eski) yoki
//             * ilova ishlayotganda kadrlar sekinlashsa (o'lchov: ketma-ket kadrlar orasidagi vaqt);
//   off     — animatsiyasiz: tizimda "Animatsiyani kamaytirish" / "Remove animations" yoqilgan
//             (Android'da quvvat tejash rejimi ham animatsiya masshtabini 0 qiladi — shu sozlama orqali keladi).
//
// Ro'yxatlar: element faqat ekran ochilgandagi birinchi "to'lqinda" paydo bo'lish animatsiyasini oladi;
// skroll paytida yangi chizilgan elementlar animatsiyasiz chiqadi (skroll silliq qoladi).
import { useEffect, useState } from 'react';
import { AccessibilityInfo, AppState, Platform } from 'react-native';

export type MotionMode = 'full' | 'lite' | 'off';

let reduced = false;
let slowDevice = Platform.OS === 'android' && typeof Platform.Version === 'number' && Platform.Version < 28;
let janky = false;
const listeners = new Set<(m: MotionMode) => void>();

export const motionMode = (): MotionMode => (reduced ? 'off' : slowDevice || janky ? 'lite' : 'full');
const emit = () => {
  const m = motionMode();
  listeners.forEach((fn) => fn(m));
};

AccessibilityInfo.isReduceMotionEnabled().then((v) => { reduced = !!v; emit(); }).catch(() => {});
AccessibilityInfo.addEventListener?.('reduceMotionChanged', (v: boolean) => { reduced = !!v; emit(); });

// Kadr o'lchovi: 2 soniya davomida requestAnimationFrame oralig'i. O'rtacha > 26 ms (< ~38 FPS) yoki
// uzun qotishlar (> 80 ms) ko'p bo'lsa — yengil rejim. Ilova har safar oldinga chiqqanda qayta o'lchanadi,
// telefon tezlashsa (masalan, boshqa ilova yopilsa) — oddiy rejimga qaytadi.
let probing = false;
function probeFrames() {
  if (probing || reduced || typeof requestAnimationFrame !== 'function') return;
  probing = true;
  const deltas: number[] = [];
  let last = 0;
  const started = Date.now();
  const tick = (ts: number) => {
    if (last) deltas.push(ts - last);
    last = ts;
    if (Date.now() - started < 2000) {
      requestAnimationFrame(tick);
      return;
    }
    probing = false;
    if (deltas.length < 10) return;
    const avg = deltas.reduce((a, b) => a + b, 0) / deltas.length;
    const stalls = deltas.filter((d) => d > 80).length;
    const next = avg > 26 || stalls >= 4;
    if (next !== janky) {
      janky = next;
      emit();
    }
  };
  requestAnimationFrame(tick);
}
setTimeout(probeFrames, 2500);                 // ishga tushish og'irligi o'lchovga kirmasin
AppState.addEventListener('change', (s) => { if (s === 'active') setTimeout(probeFrames, 800); });

export function useMotion(): MotionMode {
  const [m, setM] = useState(motionMode);
  useEffect(() => {
    listeners.add(setM);
    setM(motionMode());
    return () => { listeners.delete(setM); };
  }, []);
  return m;
}

/** Davomiylik rejimga moslab: full — o'zi, lite — 60%, off — 0 */
export const dur = (ms: number, m: MotionMode = motionMode()) => (m === 'off' ? 0 : m === 'lite' ? Math.round(ms * 0.6) : ms);

// Paydo bo'lish "to'lqini": oxirgi FadeIn dan 700 ms o'tgach birinchisi yangi to'lqin boshlaydi; to'lqin
// boshlanganidan 450 ms ichida chizilganlar animatsiya oladi, keyingilari (skroll) — darhol ko'rinadi.
let waveStart = 0;
let lastMount = 0;
export function shouldAnimateEnter(): boolean {
  const now = Date.now();
  if (now - lastMount > 700) waveStart = now;
  lastMount = now;
  return now - waveStart < 450;
}

/** Uzun ro'yxatlar uchun umumiy sozlama: kichik partiyalar, ekrandan tashqaridagilarni ushlab turmaslik —
 *  skroll paytida JS oqimi bo'shroq qoladi */
export const LIST_PERF = {
  initialNumToRender: 8,
  maxToRenderPerBatch: 6,
  updateCellsBatchingPeriod: 40,
  windowSize: 9,
  removeClippedSubviews: Platform.OS === 'android',
} as const;
