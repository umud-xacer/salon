// Xodim kabineti: narxlar setkasi (faqat o'qish) — veb-paneldagi "Narxlar setkasi" bilan bir xil (GET price-grid).
// Faqat appointments.view_all huquqi borlar (direktor, administrator, qabulxona); usta tabni ko'rmaydi, server ham 403 beradi.
import { useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { RefreshControl, ScrollView, Text, TextInput, View } from 'react-native';

import { api, ApiError } from '../../src/api';
import { useAuth } from '../../src/auth';
import { pick, t } from '../../src/i18n';
import { canSeePrices, membershipTitle, useStaffBusiness } from '../../src/staffBusiness';
import { EmptyState, FadeIn, Icon, makeStyles, money, useTabSpace, useTheme, useTopInset, useType } from '../../src/ui';
import { useOnReconnect } from '../../src/connection';

type GridService = { id: number; name: string; name_ru: string | null; category: string | null; category_ru: string | null; duration_min: number; price: number };
type GridStaff = { id: number; full_name: string; title: string | null };
type GridCell = { member_id: number; service_id: number; price: number; duration_min: number; custom_price: boolean; custom_duration: boolean };
type Grid = { services: GridService[]; staff: GridStaff[]; cells: GridCell[] };

const dur = (m: number) => (m >= 60 ? (m % 60 ? t("{a} soat {b} daq", { a: Math.floor(m / 60), b: m % 60 }) : t("{a} soat", { a: m / 60 })) : t("{a} daq", { a: m }));

export default function StaffPrices() {
  const { me } = useAuth();
  const { current } = useStaffBusiness(me);
  const top = useTopInset(12);
  const tabSpace = useTabSpace();
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const [grid, setGrid] = useState<Grid | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [q, setQ] = useState('');
  const businessId = current?.business_id;
  const allowed = current ? canSeePrices(current) : false;

  const load = useCallback(async () => {
    if (!businessId || !allowed) return;
    try {
      setGrid(await api<Grid>(`/businesses/${businessId}/price-grid`));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? 'forbidden' : e instanceof Error ? e.message : t("Server bilan aloqa yo'q"));
    }
  }, [businessId, allowed]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useOnReconnect(() => { void load(); });

  const cell = useMemo(() => {
    const m = new Map<string, GridCell>();
    grid?.cells.forEach((x) => m.set(`${x.member_id}:${x.service_id}`, x));
    return m;
  }, [grid]);
  const groups = useMemo(() => {
    const term = q.trim().toLowerCase();
    const out: [string, GridService[]][] = [];
    for (const sv of grid?.services ?? []) {
      if (term && !`${sv.name} ${sv.name_ru ?? ''}`.toLowerCase().includes(term)) continue;
      const key = sv.category ? pick(sv.category, sv.category_ru) : t("Boshqa");
      const g = out.find(([k]) => k === key);
      if (g) g[1].push(sv); else out.push([key, [sv]]);
    }
    return out;
  }, [grid, q]);

  const refresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };

  return (
    <ScrollView style={{ flex: 1, backgroundColor: c.bg }} keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ paddingTop: top, paddingBottom: tabSpace, paddingHorizontal: 16 }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.accent} />}>
      <Text style={ty.display}>{t("Narxlar")}</Text>
      {current && <Text style={[ty.small, { marginTop: 2 }]} numberOfLines={1}>{membershipTitle(current)}</Text>}

      {(!allowed || error === 'forbidden') && (
        <EmptyState icon="lock-closed-outline" title={t("Ruxsat yo'q")}
          text={t("Narxlar setkasi faqat direktor, administrator va qabulxona uchun.")} />
      )}
      {allowed && error && error !== 'forbidden' && (
        <EmptyState icon="cloud-offline-outline" title={t("Yuklab bo'lmadi")} text={error} action={t("Qayta urinish")} onAction={() => { void load(); }} />
      )}
      {allowed && !error && grid?.services.length === 0 && (
        <EmptyState icon="pricetags-outline" title={t("Hali xizmat qo'shilmagan")} />
      )}

      {allowed && !error && grid && grid.services.length > 0 && (
        <>
          <View style={s.search}>
            <Icon name="search" size={18} color={c.muted} />
            <TextInput value={q} onChangeText={setQ} placeholder={t("Xizmat nomi")} placeholderTextColor={c.muted}
              style={s.searchInput} autoCorrect={false} clearButtonMode="while-editing" accessibilityLabel={t("Xizmat nomi")} />
          </View>
          <View style={s.legend}>
            <View style={[s.dot, { backgroundColor: c.accent }]} />
            <Text style={[ty.small, { fontSize: 12 }]}>{t("ustaga alohida narx yoki vaqt")}</Text>
          </View>
          {groups.length === 0 && <Text style={[ty.small, { textAlign: 'center', marginTop: 24 }]}>{t("Topilmadi")}</Text>}
          {groups.map(([group, items], gi) => (
            <View key={group} style={{ marginTop: 14 }}>
              <Text style={s.group}>{group.toUpperCase()}</Text>
              {items.map((sv, i) => {
                const rows = grid.staff.map((m) => [m, cell.get(`${m.id}:${sv.id}`)] as const).filter(([, x]) => x);
                return (
                  <FadeIn key={sv.id} delay={Math.min(gi * 3 + i, 8) * 30}>
                    <View style={s.card}>
                      <Text style={[ty.body, { fontWeight: '700' }]}>{pick(sv.name, sv.name_ru)}</Text>
                      <Text style={[ty.small, { marginTop: 2 }]}>{dur(sv.duration_min)} · {money(sv.price)}</Text>
                      {rows.length === 0 ? (
                        <Text style={[ty.small, { marginTop: 8 }]}>{t("Usta biriktirilmagan")}</Text>
                      ) : (
                        <View style={s.rows}>
                          {rows.map(([m, x], k) => (
                            <View key={m.id} style={[s.row, k > 0 && s.rowLine]}>
                              <Text style={[ty.small, { flex: 1, color: c.text }]} numberOfLines={1}>{m.full_name}</Text>
                              <Text style={[ty.small, { fontSize: 12 }, x!.custom_duration && { color: c.accent, fontWeight: '700' }]}>{dur(x!.duration_min)}</Text>
                              <Text style={[ty.small, s.price, x!.custom_price && { color: c.accent }]}>{money(x!.price)}</Text>
                            </View>
                          ))}
                        </View>
                      )}
                    </View>
                  </FadeIn>
                );
              })}
            </View>
          ))}
        </>
      )}
    </ScrollView>
  );
}

const useStyles = makeStyles((c) => ({
  search: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 16, paddingHorizontal: 14, height: 48, borderRadius: 16,
    backgroundColor: c.surface, borderWidth: 1, borderColor: c.line },
  searchInput: { flex: 1, fontSize: 16, color: c.text },
  legend: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 10 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  group: { fontSize: 12, fontWeight: '700', color: c.muted, letterSpacing: 0.6, marginBottom: 8, marginLeft: 4 },
  card: { padding: 14, borderRadius: 20, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line, marginBottom: 10 },
  rows: { marginTop: 10, borderTopWidth: 1, borderTopColor: c.line },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 8 },
  rowLine: { borderTopWidth: 1, borderTopColor: c.line },
  price: { minWidth: 104, textAlign: 'right', color: c.text, fontWeight: '700' },
}));
