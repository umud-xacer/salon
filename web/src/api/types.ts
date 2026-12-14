// Backend javoblari (app/schemas). Maydon qo'shilsa, avval shu yerda.
export type Panel = "admin" | "staff";

export interface User {
  id: number;
  phone: string;
  full_name: string;
  language: string;
  is_superadmin: boolean;
  must_change_password: boolean;
}

export type PasswordStatus = "none" | "issued" | "temporary" | "own";

export interface Membership {
  member_id: number;
  business_id: number;
  business_name: string;
  business_slug: string;
  business_kind: string;
  staff_titles?: string[];
  business_type_name?: string | null;
  business_type_name_ru?: string | null;
  staff_word?: string | null;
  business_status: "pending" | "active" | "blocked";
  business_active: boolean;
  subscription_ends_at: string | null;
  operational: boolean;
  role: "owner" | "manager" | "receptionist" | "staff";
  panel: Panel;
  title: string | null;
  permissions: string[];
  modules: string[];
  // Tarmoq (filiallar): chain_id — asosiy kompaniya id si; almashtirgich shu bo'yicha guruhlaydi
  parent_id?: number | null;
  chain_id?: number | null;
  chain_name?: string | null;
  branch_name?: string | null;
  has_reception?: boolean;          // faol Administrator bor: oddiy xodim to'lov olmaydi, bronni faqat o'ziga qo'shadi
}

export interface Me {
  user: User;
  workspace: "superadmin" | "business" | "client";
  memberships: Membership[];
}

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  user: User;
}

export interface Appointment {
  id: number;
  member_id: number;
  member_name: string | null;
  status: string;
  starts_at: string;
  ends_at: string;
  total_price: number;
  services: string[];
  services_ru?: string[];
  client_name: string | null;
  client_phone: string | null;
  confirm_by?: string | null;        // 'pending': shu vaqtgacha tasdiqlanmasa — avtomatik bekor qilinadi
  cancel_reason?: string | null;
  arrived_at?: string | null;        // "Mijoz keldi" belgisi
  payment_confirmed_at?: string | null;  // "To'lov qabul qilindi" (sql/080)
  processing_offset_min?: number;    // kutish oynasi (usta bo'sh) — bron boshidan daqiqa
  processing_min?: number;
  buffer_min?: number;               // tugagach usta band (tozalash)
  client_alert?: string | null;      // jamoa uchun ogohlantirish (mijoz kartochkasidan)
  client_allergies?: string | null;
  client_backup_phone?: string | null; // mijoz ilovada kiritgan zaxira raqam
  client_medical?: string[];          // anketadagi tibbiy ogohlantirishlar
  resource_id?: number | null;        // xona / kreslo / apparat
  resource_name?: string | null;
}

export interface CancelReason {
  id: number;
  name: string;
  sort_order: number;
}

export interface CalendarStaff {
  id: number;
  full_name: string;
  title: string | null;
}

export interface CalendarData {
  start: string;
  days: number;
  hour_from: number;
  hour_to: number;
  staff: CalendarStaff[];
  appointments: Appointment[];
  blocks?: CalendarBlock[];
  resources?: CalendarResource[];
}

export interface CalendarResource {
  id: number;
  name: string;
  kind: "chair" | "room" | "device";
  capacity: number;
  status: "active" | "maintenance";
}

export interface Resource extends CalendarResource {
  cleanup_min: number;
  opens_at: string | null;
  closes_at: string | null;
  service_ids: number[];
  member_ids: number[];
  upcoming: number;
}

/** Band oraliq: blok (tushlik, tozalash...) yoki ta'til */
export interface CalendarBlock {
  id: number;
  member_id: number;
  starts_at: string;
  ends_at: string;
  is_block: boolean;               // false — ta'til (Xodimlar bo'limida)
  type_id: number | null;
  title: string | null;
  note: string | null;
}

export interface WaitlistEntry {
  id: number;
  business_id: number;
  business_name?: string | null;
  client_id: number;
  client_name: string | null;
  client_phone: string | null;
  has_account: boolean;
  service_id: number;
  service_name: string;
  member_id: number | null;
  member_name: string | null;
  date_from: string;
  date_to: string;
  time_from: string | null;
  time_to: string | null;
  note: string | null;
  status: "waiting" | "offered" | "booked" | "expired" | "cancelled";
  source: "admin" | "app";
  offered_member_id: number | null;
  offered_member_name: string | null;
  offered_starts_at: string | null;
  offered_at: string | null;
  appointment_id: number | null;
  created_at: string;
  position: number | null;
}

export interface WaitlistSummary {
  waiting: number;
  offered: number;
}

export interface BlockType {
  id: number;
  name: string;
  duration_min: number;
  sort_order: number;
}

export interface ReceptionOptions {
  services: { id: number; name: string; duration_min: number; price: number }[];
  staff: (CalendarStaff & { service_ids: number[]; prices: Record<number, number> })[];
}

export interface Slot {
  starts_at: string;
  ends_at: string;
  time: string;
  free_staff?: number;
}

export interface Client {
  id: number;
  full_name: string;
  phone: string | null;      // telefonsiz kelgan mijoz (sql/085)
}

export interface ScheduleDay {
  weekday: number;
  start_time: string;
  end_time: string;
  breaks: { start: string; end: string }[];
}

export interface Member {
  id: number;
  user_id: number;
  role: Membership["role"];
  full_name: string;
  phone: string;
  title: string | null;
  is_active: boolean;
  is_bookable: boolean;
  password_block: string | null;
  password_status: PasswordStatus;
  password_changed_at: string | null;
}

export interface MemberPermission {
  code: string;
  description: string | null;
  module_code: string | null;
  module_enabled: boolean;
  role_default: boolean;
  override: boolean | null;
  effective: boolean;
}

export interface MemberService {
  service_id: number;
  custom_price: number | null;
  custom_duration: number | null;
}

export interface Service {
  id: number;
  name: string;
  name_ru?: string | null;
  description: string | null;
  category_id: number | null;
  duration_min: number;
  price: number;
  is_active: boolean;
  processing_offset_min?: number;   // kutish oynasi boshlanishi (daqiqa)
  processing_min?: number;          // kutish: usta bo'sh
  buffer_min?: number;              // tugagach usta band (tozalash)
}

export interface ServiceCategory {
  id: number;
  name: string;
  name_ru?: string | null;
  sort_order: number;
  service_count?: number;   // faol xizmatlar soni
}

export interface TimeOff {
  id: number;
  starts_at: string;
  ends_at: string;
  reason: string | null;
}

export type ClientGender = "male" | "female";
export type ClientSource = "instagram" | "telegram" | "recommendation" | "walk_by" | "google" | "chronix" | "advert" | "other";

export interface ClientRecord extends Client {
  notes: string | null;
  has_account: boolean;
  backup_phone?: string | null;      // ilovadagi mijozning zaxira raqami
  medical_alerts?: string[];         // anketalardagi xavfli javoblar
  visits: number;
  total_spent: number;
  last_visit: string | null;
  created_at?: string;
  birth_date?: string | null;
  gender?: ClientGender | null;
  source?: ClientSource | null;
  // Salonning ichki ma'lumoti (mijoz ko'rmaydi)
  tags?: string[];
  alert?: string | null;
  allergies?: string | null;
  notes_count?: number;
}

export interface ClientNote {
  id: number;
  body: string;
  author: string | null;
  created_at: string;
  can_delete: boolean;
}

export interface Region {
  name: string;
  districts: string[];
}

export interface ReverseAddress {
  address: string;
  region: string | null;
  district: string | null;
  display: string;
}

/** Direktor saqlagan joy: Super Admin tasdiqlagunga qadar ilovada ko'rinmaydi (sql/089) */
export interface LocationRequest {
  id: number;
  status: "pending" | "rejected";
  region: string | null;
  city: string | null;
  address: string | null;
  lat: number | null;
  lng: number | null;
  moved_m: number | null;            // hozir ilovada turgan nuqtadan masofa
  submitted_at: string;
  reject_reason: string | null;
}

export interface BusinessProfile {
  id: number;
  slug: string;
  name: string;
  branch_name?: string | null;     // filial yorlig'i
  parent_name?: string | null;     // filial bo'lsa — asosiy kompaniya
  description: string | null;
  phone: string | null;
  region: string | null;
  city: string | null;
  address: string | null;
  lat: number | null;                // manzil va nuqta — tasdiqlangan (ilovada ko'rinadigan) joy
  lng: number | null;
  location_request: LocationRequest | null;
  is_listed: boolean;
  category_name: string;
  default_opens_at: string;
  default_closes_at: string;
  is_solo_mode?: boolean;            // yakka: direktor — yagona mutaxassis (062)
}

export interface ReportDay {
  date: string;
  income: number;
  refunds: number;
  expenses: number;
  bookings: number;
}

export interface Report {
  ledger: LedgerTotals;
  date_from: string;
  date_to: string;
  money: { income: number; refunds: number; net_income: number; expenses: number; profit: number;
           prev_net_income: number; prev_profit: number };
  methods: { method: string; income: number; refunds: number }[];
  expenses_by_category: { name: string; amount: number }[];
  bookings: { total: number; by_status: Record<string, number>; by_source: Record<string, number>;
              completed: number; completed_revenue: number; avg_check: number; cancel_rate: number;
              no_show?: number; no_show_unmarked?: number; unclosed?: number;
              awaiting_payment?: number; awaiting_payment_sum?: number };
  services: { name: string; name_ru?: string | null; count: number; revenue: number }[];
  categories?: { category_id: number | null; name: string | null; name_ru?: string | null; count: number;
                 revenue: number }[];
  staff: { member_id: number; name: string; bookings: number; completed: number; no_show: number; revenue: number; services?: number;
           no_show_unmarked?: number; unclosed?: number; cancelled?: number; awaiting_payment?: number;
           gross?: number; discount?: number; commission_percent?: number | null; commission?: number | null }[];
  staff_totals?: { services_gross: number; house_gross: number; gross: number; revenue: number } | null;
  cancel_reasons?: { reason: string | null; count: number }[];
  clients: { total: number; new: number; returning: number };
  daily: ReportDay[];
}

export interface ServicePreset {
  name: string;
  duration_min: number;
  price: number;
  category?: string | null;
  name_ru?: string | null;
  category_ru?: string | null;
}

export interface BusinessType {
  id: number;
  slug: string;
  kind: string;
  name_uz: string;
  name_ru: string;
  icon: string | null;
  sort_order: number;
  is_active: boolean;
  opens_at: string;
  closes_at: string;
  service_presets: ServicePreset[];
  staff_titles: string[];
  staff_word?: string | null;
  business_count: number;
}

export interface ServicePresets {
  category_name: string;
  category_name_ru?: string | null;
  presets: (ServicePreset & { exists: boolean })[];
}

export interface BusinessHours {
  weekday: number;
  opens_at: string;
  closes_at: string;
}

export interface BusinessPhoto {
  id: number;
  url: string;
  sort_order: number;
}

export interface ModuleInfo {
  code: string;
  name: string;
}

export interface BusinessAdmin {
  id: number;
  name: string;
  slug: string;
  category_id: number;
  region: string | null;
  city: string | null;
  address: string | null;
  lat: number | null;
  lng: number | null;
  location_request: LocationRequest | null;
  status: "pending" | "active" | "blocked";
  is_active: boolean;
  subscription_ends_at: string | null;
  monthly_fee: number;
  plan_id: number | null;
  plan_name: string | null;
  last_payment_at: string | null;
  last_payment_amount: number | null;
  last_payment_method: string | null;
  paid_total: number;
  operational: boolean;
  owner_name: string | null;
  owner_phone: string | null;
  owner_password_status: PasswordStatus | null;
  owner_password_changed_at: string | null;
  owner_password_self_changed: boolean;      // hozirgi parolni direktorning o'zi almashtirgan
  owner_member_id: number | null;
  parent_id?: number | null;
  parent_name?: string | null;
  branch_name?: string | null;
  branch_count?: number;
  owner_user_id?: number | null;
  owner_status?: string | null;
  owner_last_login_at?: string | null;
  type_name?: string | null;
  staff_count: number;
  service_count: number;
  hours_count: number;
  photo_count: number;
  rating_avg: number;
  rating_count: number;
  modules: string[];
}

export interface Payment {
  id: number;
  appointment_id: number | null;
  amount: number;
  method: string;
  status: "paid" | "refunded" | "pending" | "failed";
  paid_at: string;
  note: string | null;
  received_by_name: string | null;
  client_name: string | null;
  refunded_at: string | null;
  refund_reason: string | null;
  refunded_by_name: string | null;
}

export interface AppointmentPayments {
  appointment_id: number;
  payable: boolean;
  price: number;                          // chegirmasiz narx
  discount: number;
  bonus: number;
  total: number;                          // price − discount − bonus
  paid: number;
  due: number;
  payments: Payment[];
  status?: string;                        // bron holati: "To'lov qabul qilindi" faqat yakunlangan bronda
  payment_confirmed_at?: string | null;   // to'lov tasdiqlangan — hisobot/oylikka shundan keyin tushadi
}

export interface LedgerTotals {       // price − discount − bonus = paid + due
  visits: number;
  walk_ins: number;
  price: number;
  discount: number;
  bonus: number;
  paid: number;
  due: number;
  debtors: number;
}

export interface LedgerVisit {
  id: number;
  starts_at: string;
  status: string;
  source: string;
  client_name: string | null;
  nameless: boolean;                  // ismi so'ralmagan (ko'chadan kelgan)
  member_name: string | null;
  services: string[];
  services_ru?: string[];
  price: number;
  discount: number;
  bonus: number;
  paid: number;
  due: number;
  methods: string[];
}

export interface CashPeriod {
  date_from: string;
  date_to: string;
  income: number;
  refunds: number;
  expenses: number | null;
  net: number | null;
  methods: { method: string; income: number; refunds: number }[];
  totals: LedgerTotals;
  visits: LedgerVisit[];
  payments: Payment[];
}

export interface Product {
  id: number;
  name: string;
  sku: string | null;
  category: string | null;
  barcode: string | null;
  unit: string;
  cost_price: number;
  sale_price: number;
  min_qty: number;
  current_qty: number;
  is_active: boolean;
  is_low: boolean;
}

export interface InventorySummary {
  products: number;
  low_count: number;
  stock_value: number;
  low: Product[];
}

export interface StockMovement {
  id: number;
  product_id: number;
  product_name: string;
  unit: string;
  type: string;
  qty: number;
  unit_cost: number | null;
  note: string | null;
  created_by_name: string | null;
  created_at: string;
}

export interface Compensation {
  member_id: number;
  full_name: string;
  role: string;
  title: string | null;
  base_salary: number;
  commission_percent: number;
  pay_type?: "monthly" | "daily" | "hourly";
  daily_rate?: number;
  hourly_rate?: number;
  late_penalty?: number;
  absence_penalty?: number;
}

export interface Payroll {
  id: number;
  member_id: number;
  full_name: string;
  title: string | null;
  period_start: string;
  period_end: string;
  base_salary: number;
  revenue: number;
  commission_percent: number;
  commission: number;
  bonus: number;
  deductions: number;
  advances: number;                  // shu oylikdan ayirilgan (qoralamada — ayiriladigan) avanslar
  clients: number;                   // shu davrda pul tushgan tashriflar soni
  pay_type?: "monthly" | "daily" | "hourly";
  worked_days?: number;              // tabel ko'rsatkichlari
  worked_minutes?: number;
  late_count?: number;
  absent_days?: number;
  penalties?: number;                // asosiy maoshdan ayirilgan jarimalar
  total: number;
  status: "draft" | "approved" | "paid";
  note: string | null;
  approved_at: string | null;
  paid_at: string | null;
}

export interface Advance {
  id: number;
  member_id: number;
  full_name: string;
  amount: number;
  given_on: string;
  note: string | null;
  settled: boolean;                  // oylikdan ayirilgan — bekor qilib bo'lmaydi
  carried: boolean;                  // oldingi davrdan ko'chgan qoldiq
  created_by_name: string | null;
}

export interface AdvanceList {
  month: string;
  open_total: number;
  items: Advance[];
}

// Tashrif qatori: xizmat + uni bajargan xodim (yoki muassasa hisobiga)
export interface VisitLine {
  id: number;
  service_id: number;
  service_name: string;
  service_name_ru: string;
  price: number;
  duration_min: number;
  house: boolean;
  member_id: number | null;
  member_name: string | null;
  category_id: number | null;
  category_name: string | null;
  category_name_ru: string | null;
}

export interface VisitLines {
  appointment_id: number;
  status: string;
  total: number;
  lines: VisitLine[];
}

export interface Receipt {
  appointment_id: number;
  business_name: string;
  business_address: string | null;
  business_phone: string | null;
  client_name: string | null;
  client_phone: string | null;
  starts_at: string;
  status: string;
  printed_at: string;
  sections: { category_id: number | null; name: string | null; name_ru: string | null; subtotal: number;
              lines: VisitLine[] }[];
  subtotal: number;
  discount: number;
  total: number;
  paid: number;
  due: number;
  payments: { method: string; amount: number; paid_at: string }[];
}

export interface WalkInOption {
  member_id: number;
  full_name: string;
  title: string | null;
  price: number;
  duration_min: number;
  free: boolean;
  busy_until: string | null;
  on_shift: boolean;
  busy_from: string | null;       // kelajakda bo'lsa: hozir bo'sh, lekin xizmat shu vaqtgacha tugamaydi
  room_free: boolean;             // kerakli xona/kreslo bormi
}

export interface PayrollList {
  month: string;
  total: number;
  paid: number;
  items: Payroll[];
}

export interface ExpenseCategory {
  id: number;
  name: string;
}

export interface Expense {
  id: number;
  category_id: number | null;
  category_name: string | null;
  amount: number;
  spent_at: string;
  note: string | null;
  created_by_name: string | null;
}

export interface ExpenseList {
  total: number;
  items: Expense[];
}

// ─── Super Admin: obuna to'lovlari va platforma statistikasi (W7) ──────────
// Eski yozuvlar (tarixda ko'rinadi): naqd, karta, bank o'tkazmasi, bepul. Yangi uzaytirish — faqat Payme/Click
export type LegacySubscriptionMethod = "cash" | "card" | "transfer" | "free";
export type RenewMethod = "payme" | "click";
export type SubscriptionMethod = LegacySubscriptionMethod | RenewMethod;
export interface RenewQuote {
  business_id: number;
  plan_name: string | null;
  monthly: number;
  days: number;
  months: number | null;
  discount_pct: number;
  period_amount: number;
  charges_amount: number;
  amount: number;
  lines: { kind: string; label: string; amount: number }[];
}

// Onlayn obuna to'lovi (app/api/v1/billing.py)
export type BillingProvider = "payme" | "click";

export interface BillingPackage {
  months: number;                  // 0 = faqat keyingi 1-sanagacha (kunbay)
  discount_pct: number;
  amount: number;                  // jami to'lov
  full_amount: number;
  prorate_days: number;
  prorate_amount: number;
  months_amount: number;
  charges_amount: number;
  ends_at: string | null;
}

export interface BillingLine {
  kind: "base" | "branch" | "module";
  business_id: number | null;
  module_code: string | null;
  label: string;
  discount_pct: number;
  amount: number;
}

export interface BillingCharge {
  id: number;
  kind: "activation" | "branch";
  business_id: number;
  business_name: string;
  amount: number;
  period_from: string;
  period_to: string;
  pay_by: string | null;            // to'lanmasa shu payt yopiladi
}

export interface BillingAddon {
  module_code: string;
  name: string;
  monthly_fee: number;
  state: "off" | "active" | "cancelling" | "gift";
  until: string | null;
  price_now: number | null;
}

export interface BillingOrder {
  id: number;
  kind?: "renew" | "module" | "charges";
  months: number;
  amount: number;
  provider: BillingProvider;
  status: "created" | "paid" | "cancelled";
  created_at: string;
  paid_at: string | null;
}

export interface BillingPlan {
  id: number;
  name: string;
  name_ru: string | null;
  monthly_fee: number;
  is_active: boolean;
  sort_order: number;
  branch_discount_pct?: number;
  business_count: number;
  updated_businesses?: number | null;
}

export interface BillingPackageAdmin {
  months: number;
  discount_pct: number;
  is_active: boolean;
}

export interface BillingInfo {
  business_id: number;
  business_name: string;
  status: string;
  monthly_fee: number;
  subscription_ends_at: string | null;
  operational: boolean;
  days_left: number | null;
  providers: Record<BillingProvider, boolean>;
  packages: BillingPackage[];
  orders: BillingOrder[];
  lines: BillingLine[];
  charges: BillingCharge[];
  charges_total: number;
  addons: BillingAddon[];
  this_ends_at: string | null;
}

export interface SubscriptionPayment {
  id: number;
  business_id: number | null;
  business_name: string;
  days: number;
  amount: number;
  method: SubscriptionMethod;
  note: string | null;
  ends_at: string;
  created_by_name: string | null;
  created_at: string;
}

export interface PlatformStats {
  businesses_total: number;
  businesses_operational: number;
  businesses_suspended: number;
  businesses_pending: number;
  businesses_blocked: number;
  businesses_listed: number;
  expiring_soon: { id: number; name: string; subscription_ends_at: string; owner_phone: string | null }[];
  by_type: { key: string; label: string; label_ru?: string | null; count: number }[];
  users_total: number;
  clients_total: number;
  staff_total: number;
  bookings_today: number;
  bookings_30d: number;
  bookings_30d_prev: number;
  daily: { day: string; bookings: number; new_clients: number }[];
  revenue_this_month: number;
  revenue_prev_month: number;
  revenue_monthly: { month: string; amount: number; count: number }[];
  recent_payments: SubscriptionPayment[];
  reviews_total: number;
  reviews_30d: number;
  rating_avg: number | null;
  rating_top: RatingRow[];
  rating_low: RatingRow[];
}

export interface UserAdmin {
  id: number;
  phone: string;
  full_name: string;
  status: "active" | "blocked";
  is_superadmin: boolean;
  created_at: string;
  last_login_at: string | null;
  memberships: { business_id: number; business_name: string; role: string }[];
  client_of: number;
}

export interface AuditEntry {
  id: number;
  business_id: number | null;
  business_name: string | null;
  user_id: number | null;
  user_name: string | null;
  user_phone: string | null;
  action: string;
  entity_type: string;
  entity_id: number | null;
  changes: Record<string, unknown> | unknown[] | null;
  created_at: string;
}

// ─── Reyting va baholash ───────────────────────────────────────────────────
export interface ReviewSummary {
  count: number;
  rating_avg: number | null;
  cleanliness_avg: number | null;
  quality_avg: number | null;
  distribution: Record<string, number>;
}

export interface BusinessReview {
  id: number;
  author: string;
  member_id: number | null;
  member_name: string | null;
  rating: number;
  cleanliness: number | null;
  service_quality: number | null;
  comment: string | null;
  staff_rating: number | null;
  staff_comment: string | null;
  reply: string | null;
  reply_at: string | null;
  created_at: string;
  client_name?: string | null;
  client_phone?: string | null;
  appointment_id?: number;
  appointment_starts_at?: string;
  is_hidden?: boolean;
  replied_by_name?: string | null;
}

export interface ReviewsPage {
  summary: ReviewSummary;
  items: BusinessReview[];
  total?: number;
}

export interface RatingRow { id: number; name: string; category: string; category_ru?: string | null; rating_avg: number; rating_count: number }

// ─── Anketalar (058_forms.sql) ────────────────────────────────────────────────
export type FormFieldType = "text" | "textarea" | "radio" | "checkbox" | "boolean" | "date" | "number" | "file";
export interface FormField {
  id?: number;
  label: string;
  help?: string | null;
  type: FormFieldType;
  options: string[];
  required: boolean;
  alert_values: string[];
  alert_label?: string | null;
}
export interface FormTemplate {
  id: number;
  title: string;
  description: string | null;
  is_active: boolean;
  require_signature: boolean;
  fields: (FormField & { id: number })[];
  submissions: number;
}
export interface FormSubmission {
  id: number;
  template_id: number | null;
  title: string;
  fields: (FormField & { id: number })[];
  answers: Record<string, unknown>;
  alerts: string[];
  appointment_id: number | null;
  signature_file: number | null;
  signed_at: string | null;
  filled_by_name: string | null;
  created_at: string;
}
export interface ClientFile {
  id: number;
  kind: string;
  caption: string | null;
  submission_id: number | null;
  appointment_id: number | null;
  created_by_name: string | null;
  created_at: string;
}
export interface TimelineItem {
  kind: "visit" | "form" | "note" | "file";
  at: string;
  id: number;
  title: string;
  detail: string | null;
  member_name: string | null;
  status: string | null;
  amount: number | null;
  alerts: string[];
}

// ─── Tabel (060_timesheet.sql) ────────────────────────────────────────────────
export type TimesheetStatus = "work" | "late" | "absent" | "day_off" | "vacation" | "sick" | "off" | "planned" | "today";
export interface TimesheetCell {
  day: string;
  status: TimesheetStatus;
  code: string;
  planned_start: string | null;
  planned_end: string | null;
  check_in: string | null;
  check_out: string | null;
  worked_min: number;
  late_min: number;
  early_min: number;
  note: string | null;
  source: string | null;
}
export interface TimesheetTotals {
  worked_days: number;
  worked_hours: number;
  late_count: number;
  late_minutes: number;
  absent_days: number;
  day_off: number;
  vacation: number;
  sick: number;
}
export interface TimesheetRow {
  member_id: number;
  full_name: string;
  title: string | null;
  cells: TimesheetCell[];
  totals: TimesheetTotals;
}
export interface Timesheet {
  month: string;
  late_grace_min: number;
  members: TimesheetRow[];
}
export interface MyAttendance {
  today: TimesheetCell | null;
  month: TimesheetRow | null;
}
