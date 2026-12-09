// Panel bo'limlari ro'yxati. Yangi bo'lim qo'shish uchun shu yerga bitta yozuv kifoya:
// menyu ham, yo'l ham, huquq tekshiruvi ham shundan quriladi.
import {
  UserCheck,
  Armchair,
  BarChart3,
  Megaphone,
  CalendarDays,
  CalendarRange,
  CalendarClock,
  ClipboardList,
  Clock3,
  CreditCard,
  Contact,
  Hospital,
  LayoutDashboard,
  Package,
  Percent,
  Pill,
  Receipt,
  Scissors,
  Star,
  Stethoscope,
  Store,
  Tags,
  Users,
  Wallet,
  WalletCards,
  type LucideIcon,
} from "lucide-react";
import type { ComponentType } from "react";

import type { Membership, Panel } from "../api/types";
import { panelVocab, type BusinessKind, type Vocab } from "./vocab";
export { panelVocab } from "./vocab";
import { t } from "../i18n";
import { BillingPage } from "./billing/BillingPage";
import { BusinessPage } from "./business/BusinessPage";
import { CalendarPage } from "./calendar/CalendarPage";
import { ResourcesPage } from "./business/ResourcesPage";
import { BroadcastsPage } from "./clients/BroadcastsPage";
import { FormsPage } from "./clients/FormsPage";
import { ClientsPage } from "./clients/ClientsPage";
import { DashboardPage } from "./dashboard/DashboardPage";
import { CashPage, ExpensesPage } from "./finance/FinancePages";
import { InventoryPage } from "./inventory/InventoryPage";
import { MyStockPage } from "./inventory/StaffStock";
import { MyPayrollPage, PayrollPage } from "./payroll/PayrollPage";
import { PromotionsPage } from "./promotions/PromotionsPage";
import { ReportsPage } from "./reports/ReportsPage";
import { MyReviewsPage, ReviewsPage } from "./reviews/ReviewsPage";
import { MyBookingsPage, MySchedulePage, MyServicesPage } from "./schedule/StaffPages";
import { MyClientsPage } from "./schedule/StaffSelfService";
import { PriceGridPage } from "./services/PriceGridPage";
import { ServicesPage } from "./services/ServicesPage";
import { StaffPage } from "./staff/StaffPage";
import { WorkSchedulePage } from "./staff/WorkSchedulePage";
import { TimesheetPage } from "./staff/TimesheetPage";

export interface Section {
  path: string;
  label: string;
  icon: LucideIcon;
  panel: Panel;
  module?: string;                // yoqilgan bo'lishi shart bo'lgan modul
  anyPermission?: string[];       // shulardan biri bo'lsa kifoya
  ownerOnly?: boolean;            // faqat direktor (masalan, obuna to'lovi)
  alsoStaff?: boolean;            // xodim panelida ham — xodimga shu huquq shaxsan berilgan bo'lsa (mobil bilan bir xil)
  notOwner?: boolean;             // direktordan tashqari (o'z oyligi direktorda yo'q)
  unlessPermission?: string[];    // shulardan biri bo'lsa yashiriladi (to'liq bo'lim allaqachon bor)
  term?: Exclude<keyof Vocab, "titles">;   // nomi muassasa turiga qarab (Ustalar/Shifokorlar...)
  uz: string;                     // manzil: /b/1/kassa
  uzByKind?: Partial<Record<BusinessKind, string>>;   // turga qarab: dorixonada /farmatsevtlar
  labelByKind?: Partial<Record<BusinessKind, string>>; // turga qarab menyu nomi (Mijozlarim / Bemorlarim)
  iconByKind?: Partial<Record<BusinessKind, LucideIcon>>;   // klinikada qaychi emas — stetoskop
  page: ComponentType<{ membership: Membership }>;
}

export const SECTIONS: Section[] = [
  { path: "dashboard", uz: "bosh-sahifa", label: "Bosh sahifa", icon: LayoutDashboard, panel: "admin", page: DashboardPage },
  {
    path: "calendar", uz: "kalendar", uzByKind: { pharmacy: "navbat", clinic: "qabullar" }, label: "Kalendar", term: "calendar", icon: CalendarRange, panel: "admin", module: "booking",
    anyPermission: ["appointments.view_all"], page: CalendarPage,
  },
  {
    path: "cash", uz: "kassa", label: "Kassa", icon: Wallet, panel: "admin", module: "finance",
    anyPermission: ["finance.view", "payments.accept"], page: CashPage,
  },
  {
    path: "expenses", uz: "xarajatlar", label: "Xarajatlar", icon: Receipt, panel: "admin", module: "finance",
    anyPermission: ["finance.view"], page: ExpensesPage,
  },
  {
    path: "reports", uz: "hisobotlar", label: "Hisobotlar", icon: BarChart3, panel: "admin", module: "finance",
    anyPermission: ["finance.view"], page: ReportsPage,
  },
  {
    path: "inventory", uz: "ombor", uzByKind: { pharmacy: "dorilar" }, label: "Ombor", term: "inventory", icon: Package, panel: "admin", module: "inventory", alsoStaff: true,
    anyPermission: ["inventory.view"], page: InventoryPage,
  },
  {
    path: "payroll", uz: "oylik", label: "Oylik", icon: WalletCards, panel: "admin", module: "payroll",
    anyPermission: ["payroll.manage"], page: PayrollPage,
  },
  {
    path: "clients", uz: "mijozlar", uzByKind: { pharmacy: "xaridorlar", clinic: "bemorlar" }, label: "Mijozlar", term: "clients", icon: Contact, panel: "admin", module: "booking",
    anyPermission: ["clients.view"], page: ClientsPage,
  },
  { path: "staff", uz: "xodimlar", uzByKind: { pharmacy: "farmatsevtlar", clinic: "shifokorlar" }, label: "Xodimlar", term: "staff", icon: Users, panel: "admin", anyPermission: ["staff.manage"], page: StaffPage },
  {
    path: "timesheet", uz: "tabel", label: "Xodimlar tabeli", icon: UserCheck, panel: "admin",
    anyPermission: ["staff.manage", "payroll.manage"], page: TimesheetPage,
  },
  {
    path: "work-schedule", uz: "ish-jadvali", label: "Ish jadvali", icon: CalendarClock, panel: "admin",
    anyPermission: ["staff.manage"], page: WorkSchedulePage,
  },
  {
    path: "services", uz: "xizmatlar", uzByKind: { clinic: "tibbiy-xizmatlar" }, label: "Xizmatlar", term: "services", icon: Scissors, iconByKind: { clinic: Stethoscope, pharmacy: ClipboardList }, panel: "admin",
    anyPermission: ["services.manage"], page: ServicesPage,
  },
  {
    // Narxlar setkasi — faqat o'qish: qabulxona ham ko'radi (Xizmatlar sahifasi unga yopiq), usta esa "Xizmatlarim"da
    path: "price-grid", uz: "narxlar", label: "Narxlar setkasi", icon: Tags, panel: "admin", alsoStaff: true, module: "booking",
    anyPermission: ["appointments.view_all"], page: PriceGridPage,
  },
  {
    path: "promotions", uz: "aksiyalar", label: "Aksiyalar", icon: Percent, panel: "admin", module: "booking",
    anyPermission: ["business.manage"], page: PromotionsPage,
  },
  {
    path: "resources", uz: "zallar-kreslolar", uzByKind: { clinic: "kabinetlar" }, label: "Zallar va kreslolar",
    labelByKind: { clinic: "Kabinetlar va kreslolar" }, icon: Armchair, panel: "admin", module: "booking",
    anyPermission: ["business.manage"], page: ResourcesPage,
  },
  {
    path: "forms", uz: "anketalar", uzByKind: { clinic: "bemor-kartalari" }, label: "Mijoz anketalari",
    labelByKind: { clinic: "Bemor kartalari" }, icon: ClipboardList, panel: "admin", module: "booking",
    anyPermission: ["business.manage"], page: FormsPage,
  },
  {
    path: "broadcasts", uz: "ommaviy-xabar", label: "Ommaviy xabar", icon: Megaphone, panel: "admin", module: "booking",
    anyPermission: ["business.manage"], page: BroadcastsPage,
  },
  { path: "reviews", uz: "baholar", label: "Baholar", icon: Star, panel: "admin", anyPermission: ["business.manage"], page: ReviewsPage },
  { path: "business", uz: "salon", uzByKind: { pharmacy: "dorixona", clinic: "klinika" }, label: "Salon", term: "businessPage", icon: Store, iconByKind: { clinic: Hospital, pharmacy: Pill }, panel: "admin", anyPermission: ["business.manage"], page: BusinessPage },
  { path: "billing", uz: "obuna", label: "Obuna", icon: CreditCard, panel: "admin", ownerOnly: true, page: BillingPage },
  // Administrator va qabulxona ham oylik oladi va ombordan tovar olishi mumkin — mobil ilovadagidek o'zinikini
  // ko'rsin. To'liq bo'lim (Oylik / Ombor) huquqi bo'lsa, u yerda hammasi bor — dublikat menyu yo'q.
  { path: "my-payroll", uz: "oyliklarim", label: "Oyliklarim", icon: WalletCards, panel: "admin", module: "payroll", notOwner: true,
    unlessPermission: ["payroll.manage"], page: MyPayrollPage },
  { path: "my-stock", uz: "tovarlarim", label: "Tovarlarim", icon: Package, panel: "admin", module: "inventory",
    unlessPermission: ["inventory.manage"], page: MyStockPage },
  { path: "bookings", uz: "bronlarim", label: "Mening bronlarim", icon: CalendarDays, panel: "staff", page: MyBookingsPage },
  { path: "schedule", uz: "jadvalim", label: "Ish jadvalim", icon: Clock3, panel: "staff", page: MySchedulePage },
  {
    path: "my-clients", uz: "mijozlarim", uzByKind: { clinic: "bemorlarim", pharmacy: "xaridorlarim" }, label: "Mijozlarim",
    labelByKind: { clinic: "Bemorlarim", pharmacy: "Xaridorlarim" }, icon: Contact, panel: "staff", module: "booking", page: MyClientsPage,
  },
  { path: "my-services", uz: "xizmatlarim", label: "Xizmatlarim", icon: Scissors, iconByKind: { clinic: Stethoscope }, panel: "staff", page: MyServicesPage },
  { path: "my-reviews", uz: "baholarim", label: "Baholarim", icon: Star, panel: "staff", page: MyReviewsPage },
  { path: "my-payroll", uz: "oyliklarim", label: "Oyliklarim", icon: WalletCards, panel: "staff", module: "payroll",
    unlessPermission: ["payroll.manage"], page: MyPayrollPage },
  { path: "my-stock", uz: "tovarlarim", label: "Tovarlarim", icon: Package, panel: "staff", module: "inventory",
    unlessPermission: ["inventory.manage"], page: MyStockPage },
];

/** Bo'lim manzili muassasa turiga qarab (o'zbekcha). path — eski inglizcha nom, yo'naltirish uchun. */
export function sectionUrl(s: Section, kind: string | undefined): string {
  return s.uzByKind?.[kind as BusinessKind] ?? s.uz;
}

export function sectionsFor(m: Membership): Section[] {
  const v = panelVocab(m);
  return SECTIONS.filter(
    (s) =>
      (s.panel === m.panel || (s.alsoStaff === true && m.panel === "staff")) &&
      (!s.module || m.modules.includes(s.module)) &&
      (!s.ownerOnly || m.role === "owner") &&
      (!s.notOwner || m.role !== "owner") &&
      (!s.unlessPermission || !s.unlessPermission.some((p) => m.permissions.includes(p))) &&
      (!s.anyPermission || s.anyPermission.some((p) => m.permissions.includes(p))),
  ).map((s) => ({ ...s, label: s.term ? v[s.term] : t(s.labelByKind?.[m.business_kind as BusinessKind] ?? s.label), icon: s.iconByKind?.[m.business_kind as BusinessKind] ?? s.icon }));
}
