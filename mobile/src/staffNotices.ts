// Xodimga bron xabari ilova ichida: yangi/bekor/ko'chirilgan bron va "Mijoz keldi" (TZ 2026-12-15).
// Telefon push'i ishlamasa ham (Android'da Firebase ulanmagan) ilova ochiq turganda server ro'yxati tekshiriladi va
// yangisi oddiy bildirishnoma bo'lib (ovoz, banner) chiqadi. Push ishlayotgan bo'lsa takrorlanmaydi.
// "Xabarlar" belgisidagi son — ro'yxat oxirgi ochilgandan keyin kelgan o'qilmaganlar.
import * as Notifications from 'expo-notifications';
import { useSyncExternalStore } from 'react';
import { Platform } from 'react-native';

import type { Notification } from './api';
import { notificationText } from './i18n';
import { pushStatus, STAFF_NOTICE_TYPES } from './notifications';
import { deleteItemAsync, getItem, setItemAsync } from './secure';

const SHOWN = 'chronix_staff_shown';       // ko'rsatilgan xabarlar id'lari (ilova qayta ochilsa takrorlanmasin)
const OPENED = 'chronix_staff_inbox';      // "Xabarlar" ochilganda eng oxirgi xabar id'si
const FRESH_MS = 2 * 60 * 60 * 1000;       // eski o'qilmaganlar signal bermasin

function read<T>(key: string, fallback: T): T {
  try {
    const raw = getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

let shown: number[] | null = read<number[] | null>(SHOWN, null);
let openedId = read<number>(OPENED, 0);
let unread: number[] = [];
let count = 0;
const badge = new Set<() => void>();
const changed = new Set<() => void>();

function recount() {
  const next = unread.filter((id) => id > openedId).length;
  if (next === count) return;
  count = next;
  badge.forEach((fn) => fn());
}

/** Serverdagi o'qilmagan xabarlar keldi: yangilarini ko'rsatadi, sonni yangilaydi */
export async function onStaffNotices(items: Notification[]) {
  unread = items.map((n) => n.id);
  recount();
  const first = shown === null;                                // birinchi tekshiruv: oldingi xabarlar signal bermaydi
  const known = new Set(shown ?? []);
  const fresh = items.filter((n) => !known.has(n.id));
  if (!fresh.length && !first) return;
  shown = [...fresh.map((n) => n.id), ...(shown ?? [])].slice(0, 200);
  void setItemAsync(SHOWN, JSON.stringify(shown)).catch(() => {});
  if (first) return;
  const news = fresh.filter((n) => STAFF_NOTICE_TYPES.includes(n.type) && Date.now() - new Date(n.created_at).getTime() < FRESH_MS);
  if (!news.length) return;
  changed.forEach((fn) => fn());                               // kunlik jadval darhol yangilanadi
  if (pushStatus === 'ok' || Platform.OS === 'web') return;
  for (const n of news.reverse()) {
    const text = notificationText(n.title, n.body);
    await Notifications.scheduleNotificationAsync({
      identifier: `staff-${n.id}`,
      content: { title: text.title, body: text.body ?? '', sound: 'default', data: { ...(n.data ?? {}), type: n.type, notification_id: n.id } },
      trigger: Platform.OS === 'android' ? { channelId: 'booking' } : null,
    }).catch(() => {});
  }
}

/** "Xabarlar" ekrani ochildi: belgidagi son o'chadi (xabarning o'zi bosilguncha o'qilmagan bo'lib turadi) */
export function staffInboxOpened(items: Notification[]) {
  const last = items.reduce((m, n) => Math.max(m, n.id), openedId);
  if (last > openedId) {
    openedId = last;
    void setItemAsync(OPENED, String(last)).catch(() => {});
  }
  recount();
}

/** Chiqish: keyingi xodimga oldingisining soni va xabarlari o'tmasin */
export function resetStaffNotices() {
  shown = null;
  unread = [];
  recount();
  void deleteItemAsync(SHOWN).catch(() => {});
}

export function useStaffUnread(): number {
  return useSyncExternalStore((fn) => { badge.add(fn); return () => { badge.delete(fn); }; }, () => count, () => 0);
}

/** Yangi bron xabari kelganda (jadvalni yangilash uchun) */
export function onStaffBookingChange(fn: () => void) {
  changed.add(fn);
  return () => { changed.delete(fn); };
}
