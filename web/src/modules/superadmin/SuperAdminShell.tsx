// Super Admin chap menyusi: "Salonlar" (hammasi), uning ostida har bir muassasa turi, keyin "Muassasa turlari".
import { Activity, BadgeDollarSign, LifeBuoy, ClipboardCheck, BarChart3, Building2, CalendarClock, Ear, KeyRound, Layers, Leaf, Pill, Scissors, ScrollText, Smile, Sparkles, Stethoscope, Store, Users, Globe, type LucideIcon } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { api } from "../../api/client";
import { adminSignupCount } from "../../api/onboarding";

import { FaceCare } from "../../components/icons/FaceCare";
import { AppShell, type NavItem } from "../../layouts/AppShell";
import { useBusinessTypes } from "./BusinessTypesPage";
import { LOGIN_ALERTS_COUNT_KEY } from "./loginAlertsKey";
import { typeUrl, typeName } from "./typeWording";

import { t } from "../../i18n";
const ICONS: Record<string, LucideIcon> = {
  beauty_salon: Sparkles, barbershop: Scissors, pharmacy: Pill, clinic: Stethoscope, dental: Smile, ent: Ear, spa: Leaf,
  face_care: FaceCare,
};

export function SuperAdminShell({ children }: { children: ReactNode }) {
  const types = useBusinessTypes();
  // Yangi arizalar soni — har daqiqada yangilanadi
  const pending = useQuery({ queryKey: ["signup-count"], queryFn: adminSignupCount, refetchInterval: 60_000 });
  const logins = useQuery({
    queryKey: LOGIN_ALERTS_COUNT_KEY,
    queryFn: () => api<{ unread: number }>("/superadmin/login-alerts/count"),
    refetchInterval: 60_000,
  });
  const support = useQuery({
    queryKey: ["superadmin", "support", "summary"],
    queryFn: () => api<{ open: number }>("/superadmin/support/summary"),
    refetchInterval: 60_000,
  });
  const nav: NavItem[] = [
    { to: "/superadmin/arizalar", label: t("Arizalar"), icon: ClipboardCheck, badge: (pending.data?.pending ?? 0) + (pending.data?.locations ?? 0) || undefined },
    { to: "/superadmin/murojaatlar", label: t("Murojaatlar"), icon: LifeBuoy, badge: support.data?.open || undefined },
    { to: "/superadmin/kirishlar", label: t("Panelga kirishlar"), icon: KeyRound, badge: logins.data?.unread || undefined },
    { to: "/superadmin/statistika", label: t("Statistika"), icon: BarChart3 },
    { to: "/superadmin/analitika", label: t("Analitika"), icon: Activity },
    { to: "/superadmin", label: t("Muassasalar"), icon: Building2, end: true,
      badge: types.data?.reduce((n, tx) => n + tx.business_count, 0) },
    ...(types.data ?? []).filter((tx) => tx.is_active || tx.business_count > 0).map((tx) => ({
      to: `/superadmin/${typeUrl(tx)}`, label: typeName(tx), icon: ICONS[tx.slug] ?? Store, sub: true, badge: tx.business_count,
    })),
    { to: "/superadmin/turlar", label: t("Muassasa turlari"), icon: Layers },
    { to: "/superadmin/obunalar", label: t("Obunalar"), icon: CalendarClock },
    { to: "/superadmin/narxlar", label: t("Narxlar"), icon: BadgeDollarSign },
    { to: "/superadmin/direktorlar", label: t("Direktorlar"), icon: Users },
    { to: "/superadmin/jurnal", label: t("Audit jurnali"), icon: ScrollText },
    { to: "/superadmin/sayt", label: t("Sayt sozlamalari"), icon: Globe },
  ];
  return <AppShell title={t("Super Admin")} nav={nav}>{children}</AppShell>;
}
