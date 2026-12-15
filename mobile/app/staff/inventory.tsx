// Xodim kabineti: ombor (faqat ko'rish) — veb-paneldagi "Ombor" bilan bir xil ma'lumot.
// Oddiy xodim uchun shu tab "Tovarlarim": ombordan unga berilgan tovarlar va "Sarfladim" (sql/075).
// Faqat inventory.view huquqi va Ombor moduli bo'lganlar (direktor, administrator); server ham 403 beradi.
// Kirim/chiqim va sanoq — veb-panelda (narx, izoh, skaner bilan qulayroq).
import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, Text, TextInput, View } from 'react-native';

import { api, ApiError } from '../../src/api';
import { useAuth } from '../../src/auth';
import { getLang, t } from '../../src/i18n';
import { canSeeInventory, canSeeStaffStock, membershipTitle, needsOwnStock, useStaffBusiness } from '../../src/staffBusiness';
import { MyStock, StaffStockList, useStaffStock } from '../../src/StaffStock';
import { Badge, EmptyState, FadeIn, Icon, makeStyles, money, useTabSpace, useTheme, useTopInset, useType } from '../../src/ui';
import { useOnReconnect } from '../../src/connection';

type Product = {
  id: number; name: string; sku: string | null; category: string | null; barcode: string | null; unit: string;
  cost_price: number; sale_price: number; min_qty: number; current_qty: number; is_active: boolean; is_low: boolean;
};
type Summary = { products: number; low_count: number; stock_value: number; low: Product[] };
type Move = {
  id: number; product_id: number; product_name: string; unit: string; type: string; qty: number;
  unit_cost: number | null; note: string | null; created_by_name: string | null; created_at: string;
};
type Show = 'active' | 'low' | 'inactive';

const MOVE_LABELS: Record<string, string> = {
  purchase: "Kirim", sale: "Sotuv", usage: "Ishlatildi", to_staff: "Xodimga berildi",
  adjustment: "Sanoq", write_off: "Hisobdan chiqarildi",
};

const qty = (n: number) => Number(n).toLocaleString(getLang() === 'ru' ? 'ru-RU' : 'uz-UZ', { maximumFractionDigits: 3 });
const when = (iso: string) => {
  const d = new Date(iso);
  const p = (x: number) => String(x).padStart(2, '0');
  return `${p(d.getDate())}.${p(d.getMonth() + 1)} ${p(d.getHours())}:${p(d.getMinutes())}`;
};

export default function StaffInventory() {
  const { me } = useAuth();
  const { current } = useStaffBusiness(me);
  const top = useTopInset(12);
  const tabSpace = useTabSpace();
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [items, setItems] = useState<Product[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [show, setShow] = useState<Show>('active');
  const [q, setQ] = useState('');
  const [term, setTerm] = useState('');
  const [open, setOpen] = useState<number | null>(null);
  const [moves, setMoves] = useState<Record<number, Move[] | 'error'>>({});
  const businessId = current?.business_id;
  const allowed = current ? canSeeInventory(current) : false;
  const pharmacy = current?.business_kind === 'pharmacy';
  const stockOnly = !allowed && !!current && canSeeStaffStock(current);
  const [mode, setMode] = useState<'store' | 'staff' | 'mine'>('store');
  const staffStock = useStaffStock(businessId, !allowed);
  // Ombor ko'radi, lekin boshqarmaydi — o'ziga berilgan tovar va sarfi uchun "Tovarlarim" (veb bilan bir xil qoida)
  const ownTab = allowed && !!current && needsOwnStock(current);
  const myStock = useStaffStock(businessId, true);
  const loadMine = myStock.load;
  const loadStaff = useCallback(async () => {
    await Promise.all([staffStock.load(), ownTab ? loadMine() : Promise.resolve()]);
  }, [staffStock.load, ownTab, loadMine]);
  useEffect(() => { setMode('store'); }, [businessId]);       // muassasa almashsa — boshidan

  // Qidiruv: har harfda emas, yozib bo'lgach so'rov ketadi
  useEffect(() => {
    const id = setTimeout(() => setTerm(q.trim()), 350);
    return () => clearTimeout(id);
  }, [q]);

  const load = useCallback(async () => {
    if (!businessId || !allowed) return;
    try {
      const params = `show=${show}&limit=100&q=${encodeURIComponent(term)}`;
      const [sum, list] = await Promise.all([
        api<Summary>(`/businesses/${businessId}/inventory/summary`),
        api<Product[]>(`/businesses/${businessId}/products?${params}`),
      ]);
      setSummary(sum);
      setItems(list);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? 'forbidden' : e instanceof Error ? e.message : t("Server bilan aloqa yo'q"));
    }
  }, [businessId, allowed, show, term]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useOnReconnect(() => { void load(); });
  useFocusEffect(useCallback(() => { if (allowed || stockOnly) void loadStaff(); }, [allowed, stockOnly, loadStaff]));

  const toggle = async (p: Product) => {
    if (open === p.id) { setOpen(null); return; }
    setOpen(p.id);
    if (moves[p.id] && moves[p.id] !== 'error') return;
    try {
      const list = await api<Move[]>(`/businesses/${businessId}/stock-movements?product_id=${p.id}&limit=5`);
      setMoves((m) => ({ ...m, [p.id]: list }));
    } catch {
      setMoves((m) => ({ ...m, [p.id]: 'error' }));
    }
  };

  const refresh = async () => { setRefreshing(true); setMoves({}); await Promise.all([load(), loadStaff()]); setRefreshing(false); };
  const title = stockOnly ? t("Tovarlarim") : pharmacy ? t("Dorilar") : t("Ombor");

  return (
    <ScrollView style={{ flex: 1, backgroundColor: c.bg }} keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ paddingTop: top, paddingBottom: tabSpace, paddingHorizontal: 16 }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.accent} />}>
      <Text style={ty.display}>{title}</Text>
      {current && <Text style={[ty.small, { marginTop: 2 }]} numberOfLines={1}>{membershipTitle(current)}</Text>}

      {stockOnly && businessId && (
        <MyStock businessId={businessId} rows={staffStock.rows} error={staffStock.error} reload={loadStaff} />
      )}
      {allowed && (
        <View style={[s.filters, { marginTop: 14 }]}>
          {([['store', title], ['staff', t("Xodimlarda")], ...(ownTab ? [['mine', t("Tovarlarim")]] : [])] as ['store' | 'staff' | 'mine', string][]).map(([k, label]) => (
            <Pressable key={k} onPress={() => setMode(k)} accessibilityRole="tab" accessibilityState={{ selected: mode === k }}
              style={[s.chip, mode === k && { backgroundColor: c.accent, borderColor: c.accent }]}>
              <Text style={[ty.small, { fontWeight: '700', color: mode === k ? '#fff' : c.text }]}>{label}</Text>
            </Pressable>
          ))}
        </View>
      )}
      {allowed && mode === 'staff' && <StaffStockList rows={staffStock.rows} error={staffStock.error} />}
      {ownTab && mode === 'mine' && businessId && (
        <MyStock businessId={businessId} rows={myStock.rows} error={myStock.error} reload={loadMine} />
      )}

      {!stockOnly && (!allowed || error === 'forbidden') && (
        <EmptyState icon="lock-closed-outline" title={t("Ruxsat yo'q")}
          text={t("Ombor faqat direktor va administrator uchun (Ombor moduli yoqilgan bo'lsa).")} />
      )}
      {allowed && mode === 'store' && error && error !== 'forbidden' && (
        <EmptyState icon="cloud-offline-outline" title={t("Yuklab bo'lmadi")} text={error} action={t("Qayta urinish")} onAction={() => { void load(); }} />
      )}

      {allowed && mode === 'store' && !error && summary && (
        <>
          <View style={s.stats}>
            <Stat value={String(summary.products)} label={t("Mahsulot")} />
            <Stat value={String(summary.low_count)} label={t("Kam qolgan")} warn={summary.low_count > 0} />
            <Stat value={money(summary.stock_value)} label={t("Qoldiq qiymati")} />
          </View>

          <View style={s.search}>
            <Icon name="search" size={18} color={c.muted} />
            <TextInput value={q} onChangeText={setQ} placeholder={t("Nomi, artikul yoki shtrix-kod")} placeholderTextColor={c.muted}
              style={s.searchInput} autoCorrect={false} clearButtonMode="while-editing" accessibilityLabel={t("Qidirish")} />
          </View>
          <View style={s.filters}>
            {([['active', t("Hammasi")], ['low', t("Kam qolgan")], ['inactive', t("Yashirilgan")]] as [Show, string][]).map(([k, label]) => (
              <Pressable key={k} onPress={() => { setShow(k); setOpen(null); }} accessibilityRole="button" accessibilityState={{ selected: show === k }}
                style={[s.chip, show === k && { backgroundColor: c.text, borderColor: c.text }]}>
                <Text style={[ty.small, { fontWeight: '600', color: show === k ? c.bg : c.text }]}>{label}</Text>
              </Pressable>
            ))}
          </View>

          {items?.length === 0 && (
            <Text style={[ty.small, { textAlign: 'center', marginTop: 24 }]}>
              {term ? t("Topilmadi") : show === 'low' ? t("Kam qolgan mahsulot yo'q") : t("Hali mahsulot qo'shilmagan")}
            </Text>
          )}

          <View style={{ marginTop: 12 }}>
            {(items ?? []).map((p, i) => {
              const m = moves[p.id];
              return (
                <FadeIn key={p.id} delay={Math.min(i, 8) * 30}>
                  <Pressable onPress={() => { void toggle(p); }} accessibilityRole="button" accessibilityState={{ expanded: open === p.id }}
                    style={[s.card, p.is_low && { borderColor: c.danger }]}>
                    <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10 }}>
                      <View style={{ flex: 1 }}>
                        <Text style={[ty.body, { fontWeight: '700' }]}>{p.name}</Text>
                        <Text style={[ty.small, { marginTop: 2 }]} numberOfLines={1}>
                          {[p.category, p.sku].filter(Boolean).join(' · ') || t("Turkumsiz")}
                        </Text>
                      </View>
                      <View style={{ alignItems: 'flex-end' }}>
                        <Text style={[ty.h3, p.is_low && { color: c.danger }]}>{qty(p.current_qty)} {p.unit}</Text>
                        {p.is_low && <Badge label={t("Kam qoldi")} tone="danger" />}
                      </View>
                    </View>
                    <View style={s.meta}>
                      <Text style={[ty.small, { flex: 1 }]}>{t("Minimum")}: {qty(p.min_qty)} {p.unit}</Text>
                      {p.sale_price > 0 && <Text style={[ty.small, { color: c.text, fontWeight: '600' }]}>{money(p.sale_price)}</Text>}
                    </View>
                    {open === p.id && (
                      <View style={s.moves}>
                        <Text style={s.caption}>{t("Oxirgi harakatlar")}</Text>
                        {m === undefined && <Text style={ty.small}>{t("Yuklanmoqda…")}</Text>}
                        {m === 'error' && <Text style={[ty.small, { color: c.danger }]}>{t("Yuklab bo'lmadi")}</Text>}
                        {Array.isArray(m) && m.length === 0 && <Text style={ty.small}>{t("Harakat yo'q")}</Text>}
                        {Array.isArray(m) && m.map((x) => (
                          <View key={x.id} style={s.move}>
                            <View style={{ flex: 1 }}>
                              <Text style={[ty.small, { color: c.text, fontWeight: '600' }]}>{t(MOVE_LABELS[x.type] ?? x.type)}</Text>
                              <Text style={[ty.small, { fontSize: 12 }]} numberOfLines={1}>
                                {[when(x.created_at), x.created_by_name, x.note].filter(Boolean).join(' · ')}
                              </Text>
                            </View>
                            <Text style={[ty.small, { fontWeight: '700', color: x.qty < 0 ? c.danger : c.success }]}>
                              {x.qty > 0 ? '+' : ''}{qty(x.qty)} {x.unit}
                            </Text>
                          </View>
                        ))}
                      </View>
                    )}
                  </Pressable>
                </FadeIn>
              );
            })}
          </View>
          {(items?.length ?? 0) >= 100 && (
            <Text style={[ty.small, { textAlign: 'center', marginTop: 8 }]}>{t("Birinchi 100 ta ko'rsatildi — qidiruvdan foydalaning")}</Text>
          )}
          <Text style={[ty.small, { textAlign: 'center', marginTop: 16, fontSize: 12 }]}>
            {t("Kirim, chiqim va sanoq — veb-panelda")}
          </Text>
        </>
      )}
    </ScrollView>
  );
}

function Stat({ value, label, warn }: { value: string; label: string; warn?: boolean }) {
  const s = useStyles();
  const ty = useType();
  const { c } = useTheme();
  return (
    <View style={s.stat}>
      <Text style={[s.statValue, warn && { color: c.danger }]} numberOfLines={1} adjustsFontSizeToFit>{value}</Text>
      <Text style={[ty.small, { fontSize: 12 }]} numberOfLines={1}>{label}</Text>
    </View>
  );
}

const useStyles = makeStyles((c) => ({
  stats: { flexDirection: 'row', gap: 8, marginTop: 16 },
  stat: { flex: 1, paddingVertical: 12, paddingHorizontal: 8, borderRadius: 18, backgroundColor: c.surface, borderWidth: 1,
    borderColor: c.line, alignItems: 'center', gap: 2 },
  statValue: { fontSize: 17, fontWeight: '800', color: c.text },
  search: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 14, paddingHorizontal: 14, height: 48, borderRadius: 16,
    backgroundColor: c.surface, borderWidth: 1, borderColor: c.line },
  searchInput: { flex: 1, fontSize: 16, color: c.text },
  filters: { flexDirection: 'row', gap: 8, marginTop: 10, flexWrap: 'wrap' },
  chip: { paddingHorizontal: 14, height: 36, borderRadius: 18, borderWidth: 1, borderColor: c.line, backgroundColor: c.surface,
    alignItems: 'center', justifyContent: 'center' },
  card: { padding: 14, borderRadius: 20, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line, marginBottom: 10 },
  meta: { flexDirection: 'row', alignItems: 'center', marginTop: 8, paddingTop: 8, borderTopWidth: 1, borderTopColor: c.line },
  moves: { marginTop: 10, paddingTop: 10, borderTopWidth: 1, borderTopColor: c.line, gap: 8 },
  caption: { fontSize: 12, fontWeight: '700', color: c.muted, letterSpacing: 0.6, textTransform: 'uppercase' },
  move: { flexDirection: 'row', alignItems: 'center', gap: 10 },
}));
