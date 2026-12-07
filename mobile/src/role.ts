// Ilova kim uchun ochilgan: mijoz yoki xodim. Birinchi ochilishda "Men mijozman / Men xodimman" ekranida tanlanadi,
// qurilmada saqlanadi (tokenlar bilan birga) va faqat "Chiqish" bosilganda tozalanadi.
// Sinxron o'qiladi: ilova ochilganda tanlov ekrani bir lahza ham ko'rinib o'tmasin.
import * as SecureStore from './secure';

export type Role = 'client' | 'staff';
const KEY = 'chronix_role';

function initial(): Role | null {
  try {
    const v = SecureStore.getItem(KEY);
    if (v === 'client' || v === 'staff') return v;
  } catch {
    // saqlanmagan
  }
  return null;
}

let current: Role | null = initial();
export const getRole = () => current;

const listeners = new Set<(r: Role | null) => void>();
/** Rol o'zgarishini kuzatish (masalan, joylashuv so'rovi faqat mijoz tanlangandan keyin chiqsin) */
export function onRole(fn: (r: Role | null) => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

export async function saveRole(role: Role | null) {
  current = role;
  listeners.forEach((l) => l(role));
  if (role) await SecureStore.setItemAsync(KEY, role);
  else await SecureStore.deleteItemAsync(KEY);
}
