// Xodim kabineti: bir nechta muassasada (filialda) ishlasa — qaysi biri ochiq. Tanlov qurilmada saqlanadi.
import { useCallback, useState } from 'react';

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

/** Ombor (faqat ko'rish): inventory.view huquqi va muassasada Ombor moduli (server bilan bir xil) */
export const canSeeInventory = (m: Membership) =>
  !!m.permissions?.includes('inventory.view') && (m.modules ? m.modules.includes('inventory') : true);

/** "Tovarlarim": Ombor moduli yoqilgan muassasada har bir xodim o'ziga berilgan tovarlarni ko'radi (sql/075) */
export const canSeeStaffStock = (m: Membership) => !!m.modules?.includes('inventory');

/** Narxlar setkasi: direktor, administrator, qabulxona (server bilan bir xil huquq — appointments.view_all) */
export const canSeePrices = (m: Membership) =>
  m.permissions ? m.permissions.includes('appointments.view_all') : m.role !== 'staff';

export const membershipTitle = (m: Membership) =>
  m.branch_name ? `${m.business_name} · ${m.branch_name}` : m.business_name;

export function useStaffBusiness(me: Me | null) {
  const list = me?.memberships ?? [];
  const [id, setId] = useState<number | null>(saved);
  const current = list.find((m) => m.business_id === id) ?? list[0] ?? null;
  const select = useCallback((businessId: number) => {
    setId(businessId);
    SecureStore.setItemAsync(KEY, String(businessId)).catch(() => {});
  }, []);
  return { list, current, select };
}

export function clearStaffBusiness() {
  return SecureStore.deleteItemAsync(KEY).catch(() => {});
}
