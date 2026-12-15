// Xodim kabineti: oyliklarim — veb-paneldagi "Oyliklarim" (GET /businesses/{id}/my-payroll) bilan bir xil ma'lumot.
// Server faqat o'z oyliklarini beradi (RLS), qoralama ko'rinmaydi — faqat tasdiqlangan va to'langanlari.
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { RefreshControl, ScrollView, Text, View } from 'react-native';

import { api, ApiError } from '../../src/api';
import { useAuth } from '../../src/auth';
import { getLang, t } from '../../src/i18n';
import { membershipTitle, useStaffBusiness } from '../../src/staffBusiness';
import { Badge, EmptyState, FadeIn, makeStyles, money, useTabSpace, useTheme, useTopInset, useType } from '../../src/ui';
import { useOnReconnect } from '../../src/connection';

type Payroll = {
  id: number;
  period_start: string;
  period_end: string;
  base_salary: number;
  revenue: number;
  commission_percent: number;
  commission: number;
  bonus: number;
  deductions: number;
  advances: number;
  penalties: number;
  clients: number;
  worked_days: number;
  total: number;
  status: 'draft' | 'approved' | 'paid';
  note: string | null;
  paid_at: string | null;
};

const MONTHS_UZ = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr'];
const MONTHS_RU = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];

type Earnings = { completed: number; awaiting_payment?: number; gross: number; discount: number; revenue: number;
                 commission_percent: number | null; commission: number | null };

function monthName(iso: string) {
  const [y, m] = iso.split('-').map(Number);
  return `${(getLang() === 'ru' ? MONTHS_RU : MONTHS_UZ)[m - 1]} ${y}`;
}

export default function StaffPayroll() {
  const { me } = useAuth();
  const { current } = useStaffBusiness(me);
  const top = useTopInset(12);
  const tabSpace = useTabSpace();
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const [items, setItems] = useState<Payroll[] | null>(null);
  const [earn, setEarn] = useState<Earnings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const businessId = current?.business_id;

  const load = useCallback(async () => {
    if (!businessId) return;
    try {
      // "Shu oy" — hisobotdagi bilan bir xil formula (TZ 2026-12-11); xato bo'lsa karta shunchaki ko'rinmaydi
      api<Earnings>(`/businesses/${businessId}/my-earnings`).then(setEarn).catch(() => setEarn(null));
      setItems(await api<Payroll[]>(`/businesses/${businessId}/my-payroll`));
      setError(null);
    } catch (e) {
      // Oylik moduli o'chiq bo'lsa server 403 qaytaradi — bu xato emas, shunchaki bo'lim ishlatilmaydi
      if (e instanceof ApiError && e.status === 403) { setItems([]); setError('off'); }
      else setError(e instanceof Error ? e.message : t("Server bilan aloqa yo'q"));
    }
  }, [businessId]);

  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useOnReconnect(() => { void load(); });

  const refresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };
  const paidSum = (items ?? []).filter((p) => p.status === 'paid').reduce((a, p) => a + p.total, 0);
  const last = items?.[0];

  return (
    <ScrollView style={{ flex: 1, backgroundColor: c.bg }}
      contentContainerStyle={{ paddingTop: top, paddingBottom: tabSpace, paddingHorizontal: 16 }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={c.accent} />}>
      <Text style={ty.display}>{t("Oyliklarim")}</Text>
      {current && <Text style={[ty.small, { marginTop: 2 }]} numberOfLines={1}>{membershipTitle(current)}</Text>}

      {items && items.length > 0 && (
        <View style={s.stats}>
          <View style={s.stat}>
            <Text style={s.statValue} numberOfLines={1} adjustsFontSizeToFit>{money(last?.total ?? 0)}</Text>
            <Text style={[ty.small, { fontSize: 12 }]} numberOfLines={1}>{t("Oxirgi oylik")}</Text>
          </View>
          <View style={s.stat}>
            <Text style={s.statValue} numberOfLines={1} adjustsFontSizeToFit>{money(paidSum)}</Text>
            <Text style={[ty.small, { fontSize: 12 }]} numberOfLines={1}>{t("Jami to'langan")}</Text>
          </View>
        </View>
      )}

      {earn && (earn.completed > 0 || (earn.awaiting_payment ?? 0) > 0) && (
        <View style={s.card}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
            <Text style={[ty.h2, { flex: 1 }]}>{t("Shu oy")}</Text>
            <Text style={ty.small}>{t("{a} ta bajarilgan bron", { a: earn.completed })}</Text>
          </View>
          <Text style={ty.body}>
            {earn.discount > 0
              ? t("Xizmatlar {a} − chegirma {b} = {c}", { a: money(earn.gross), b: money(earn.discount), c: money(earn.revenue) })
              : t("Xizmatlar summasi: {a}", { a: money(earn.revenue) })}
          </Text>
          {earn.commission_percent ? (
            <View style={s.total}>
              <Text style={[ty.body, { flex: 1, fontWeight: '700' }]}>{t("Sizga ({a}%)", { a: earn.commission_percent })}</Text>
              <Text style={[ty.h2, { color: c.text }]}>{money(earn.commission ?? 0)}</Text>
            </View>
          ) : null}
          {(earn.awaiting_payment ?? 0) > 0 && (
            <Text style={[ty.small, { color: c.warning }]}>
              {t("Yana {a} ta yakunlangan bron to'lovi tasdiqlanmagan — «To'lov qabul qilindi» bosilgach summaga qo'shiladi.", { a: earn.awaiting_payment ?? 0 })}
            </Text>
          )}
          <Text style={ty.small}>{t("Taxminiy. Aniq summa oylik tasdiqlanganda (to'langan summalar bo'yicha) chiqadi.")}</Text>
        </View>
      )}

      {error && error !== 'off' && (
        <EmptyState icon="cloud-offline-outline" title={t("Yuklab bo'lmadi")} text={error} action={t("Qayta urinish")} onAction={() => { void load(); }} />
      )}
      {error === 'off' && (
        <EmptyState icon="wallet-outline" title={t("Oylik bo'limi yoqilmagan")}
          text={t("Muassasangizda oylik hisob-kitobi ishlatilmaydi. Savollar bo'lsa, rahbaringizga murojaat qiling.")} />
      )}
      {!error && items?.length === 0 && (
        <EmptyState icon="wallet-outline" title={t("Hali tasdiqlangan oylik yo'q")}
          text={t("Rahbaringiz oylikni tasdiqlagach, shu yerda ko'rinadi.")} />
      )}

      <View style={{ marginTop: 16 }}>
        {(items ?? []).map((p, i) => (
          <FadeIn key={p.id} delay={Math.min(i, 6) * 40}>
            <View style={s.card}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <Text style={[ty.h2, { flex: 1 }]} numberOfLines={1}>{monthName(p.period_start)}</Text>
                <Badge label={p.status === 'paid' ? t("To'langan") : t("Tasdiqlangan")} tone={p.status === 'paid' ? 'success' : 'accent'} />
              </View>
              <Row label={t("Stavka")} value={money(p.base_salary)} />
              {p.commission > 0 && <Row label={t("Foiz: {a}% × {b}", { a: p.commission_percent, b: money(p.revenue) })} value={money(p.commission)} />}
              {p.bonus > 0 && <Row label={t("Bonus")} value={money(p.bonus)} />}
              {p.penalties > 0 && <Row label={t("Jarimalar")} value={`− ${money(p.penalties)}`} />}
              {p.deductions > 0 && <Row label={t("Ushlanma")} value={`− ${money(p.deductions)}`} />}
              {p.advances > 0 && <Row label={t("Avans")} value={`− ${money(p.advances)}`} />}
              {(p.clients > 0 || p.worked_days > 0) && (
                <Text style={ty.small}>
                  {[p.worked_days > 0 && t("{a} ish kuni", { a: p.worked_days }), p.clients > 0 && t("{a} mijoz", { a: p.clients })]
                    .filter(Boolean).join(' · ')}
                </Text>
              )}
              <View style={s.total}>
                <Text style={[ty.body, { flex: 1, fontWeight: '700' }]}>{t("Qo'lga")}</Text>
                <Text style={[ty.h2, { color: c.text }]}>{money(p.total)}</Text>
              </View>
              {p.note ? <Text style={ty.small}>{p.note}</Text> : null}
            </View>
          </FadeIn>
        ))}
      </View>
    </ScrollView>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  const ty = useType();
  const { c } = useTheme();
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center' }}>
      <Text style={[ty.small, { flex: 1 }]}>{label}</Text>
      <Text style={[ty.small, { color: c.text, fontWeight: '600' }]}>{value}</Text>
    </View>
  );
}

const useStyles = makeStyles((c) => ({
  stats: { flexDirection: 'row', gap: 8, marginTop: 16 },
  stat: { flex: 1, paddingVertical: 12, paddingHorizontal: 8, borderRadius: 18, backgroundColor: c.surface, borderWidth: 1,
    borderColor: c.line, alignItems: 'center', gap: 2 },
  statValue: { fontSize: 18, fontWeight: '800', color: c.text },
  card: { padding: 16, borderRadius: 22, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line, marginBottom: 12, gap: 8 },
  total: { flexDirection: 'row', alignItems: 'center', marginTop: 4, paddingTop: 10, borderTopWidth: 1, borderTopColor: c.line },
}));
