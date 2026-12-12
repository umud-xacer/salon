// Xodim kabineti: bir nechta muassasada (filialda) ishlasa — qaysi biri ochiq. Tanlov qurilmada saqlanadi.
import { useCallback, useEffect, useState } from 'react';

import type { Me, Membership } from './api';
import { t } from './i18n';
import * as SecureStore from './secure';

const KEY = 'chronix_staff_business';

function saved(): number | null {
  try {
    const v = Number(SecureStore.getItem(KEY));
    return Number.isFinite(v) && v > 0 ? v : null;
  } catch {
    return null;
  }
}

export const ROLE_NAMES: Record<Membership['role'], string> = {
  owner: t("Direktor"),
  manager: t("Administrator"),
  receptionist: t("Qabulxona"),
  staff: t("Mutaxassis"),
};

/** Xodim faqat o'z bronlarini ko'radi (RLS); direktor/admin/qabulxona — butun muassasani */
export const seesAll = (m: Membership) => m.role !== 'staff';

/** Bron qo'shish: istalgan mutaxassisga (qabulxona, direktor) yoki faqat o'ziga (mutaxassis, sql/085) */
export const canBookAnyone = (m: Membership) => !!m.permissions?.includes('appointments.manage');
export const canBookSelf = (m: Membership) => !!m.permissions?.includes('appointments.manage_own');

/** Ombor (faqat ko'rish): inventory.view huquqi va muassasada Ombor moduli (server bilan bir xil) */
export const canSeeInventory = (m: Membership) =>
  !!m.permissions?.includes('inventory.view') && (m.modules ? m.modules.includes('inventory') : true);

/** "Tovarlarim": Ombor moduli yoqilgan muassasada har bir xodim o'ziga berilgan tovarlarni ko'radi (sql/075) */
export const canSeeStaffStock = (m: Membership) =>
  m.business_status !== 'pending' && !!m.modules?.includes('inventory');

/** "Oylik" (o'z oyligi): Oylik moduli yoqilgan bo'lsa, direktordan tashqari hammaga (veb "Oyliklarim" bilan bir xil).
 *  Modul o'chiq bo'lsa oylik umuman hisoblanmaydi — bo'sh tab ko'rsatilmaydi */
export const canSeePayroll = (m: Membership) =>
  m.role !== 'owner' && (m.modules ? m.modules.includes('payroll') : true);

/** Ombor ichida "Tovarlarim" bo'limi: ko'rish huquqi bor, lekin boshqarish yo'q (o'z sarfini shu yerda kiritadi) */
export const needsOwnStock = (m: Membership) =>
  canSeeStaffStock(m) && !m.permissions?.includes('inventory.manage');

/** Narxlar setkasi: direktor, administrator, qabulxona (server bilan bir xil huquq — appointments.view_all) */
export const canSeePrices = (m: Membership) =>
  m.permissions ? m.permissions.includes('appointments.view_all') : m.role !== 'staff';

export const membershipTitle = (m: Membership) =>
  m.branch_name ? `${m.business_name} · ${m.branch_name}` : m.business_name;

// Tanlov — bitta umumiy holat. Avval har bir ekran (pastki menyu, Bronlar, Ombor, Oylik...) o'z nusxasini
// ochilishda o'qirdi: Bronlar'da filial almashtirilsa, menyu va boshqa tablar eski muassasada qolardi.
let selected: number | null = saved();
const listeners = new Set<(id: number | null) => void>();
const setSelected = (id: number | null) => {
  selected = id;
  listeners.forEach((l) => l(id));
};

export function useStaffBusiness(me: Me | null) {
  const list = me?.memberships ?? [];
  const [id, setId] = useState<number | null>(selected);
  useEffect(() => {
    listeners.add(setId);
    setId(selected);
    return () => { listeners.delete(setId); };
  }, []);
  const current = list.find((m) => m.business_id === id) ?? list[0] ?? null;
  const select = useCallback((businessId: number) => {
    setSelected(businessId);
    SecureStore.setItemAsync(KEY, String(businessId)).catch(() => {});
  }, []);
  return { list, current, select };
}

export function clearStaffBusiness() {
  setSelected(null);
  return SecureStore.deleteItemAsync(KEY).catch(() => {});
}
