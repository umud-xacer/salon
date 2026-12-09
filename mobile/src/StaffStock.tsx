// Xodimlarga ombordan berilgan tovarlar (backend: sql/075, /staff-stock).
// StaffStockList — direktor/administrator: kimda qancha qoldi. MyStock — xodim: o'ziniki va "Sarfladim".
// Qoidalar serverda: xodim faqat o'z qoldig'idan, qoldiqdan ortiq sarf kiritib bo'lmaydi.
import { useCallback, useState } from 'react';
import { Alert, Pressable, Text, TextInput, View } from 'react-native';

import { api, ApiError } from './api';
import { getLang, t } from './i18n';
import { Badge, Button, EmptyState, FadeIn, makeStyles, useTheme, useType } from './ui';

export type StaffStockRow = {
  member_id: number; member_name: string; member_title: string | null; product_id: number; product_name: string;
  unit: string; issued: number; used: number; returned: number; qty: number; is_low: boolean; updated_at: string;
};

const qtyFmt = (n: number) => Number(n).toLocaleString(getLang() === 'ru' ? 'ru-RU' : 'uz-UZ', { maximumFractionDigits: 3 });

export function useStaffStock(businessId: number | undefined, mine: boolean) {
  const [rows, setRows] = useState<StaffStockRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    if (!businessId) return;
    try {
      setRows(await api<StaffStockRow[]>(`/businesses/${businessId}/staff-stock${mine ? '?mine=true' : ''}`));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? 'forbidden' : e instanceof Error ? e.message : t("Yuklab bo'lmadi"));
    }
  }, [businessId, mine]);
  return { rows, error, load };
}

function Row({ r, showMember, onUse }: { r: StaffStockRow; showMember: boolean; onUse?: (r: StaffStockRow, qty: number) => Promise<void> }) {
  const s = useStyles();
  const ty = useType();
  const { c } = useTheme();
  const [open, setOpen] = useState(false);
  const [val, setVal] = useState('');
  const [busy, setBusy] = useState(false);
  const n = Number(val.replace(',', '.'));
  const bad = !(n > 0) || n > r.qty;
  const save = async () => {
    if (!onUse || bad) return;
    setBusy(true);
    try {
      await onUse(r, n);
      setOpen(false);
      setVal('');
    } finally {
      setBusy(false);
    }
  };
  return (
    <View style={[s.card, r.is_low && { borderColor: c.warning }]}>
      <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10 }}>
        <View style={{ flex: 1 }}>
          <Text style={[ty.body, { fontWeight: '700' }]}>{r.product_name}</Text>
          {showMember && (
            <Text style={[ty.small, { marginTop: 2 }]} numberOfLines={1}>{r.member_name}{r.member_title ? ` · ${r.member_title}` : ''}</Text>
          )}
        </View>
        <View style={{ alignItems: 'flex-end' }}>
          <Text style={[ty.h3, r.is_low && { color: c.warning }]}>{qtyFmt(r.qty)} {r.unit}</Text>
          {r.is_low && <Badge label={t("Kam qoldi")} tone="warning" />}
        </View>
      </View>
      <Text style={[ty.small, s.meta]}>
        {t("Berilgan {a} · Sarflangan {b} · Qaytarilgan {c}", { a: qtyFmt(r.issued), b: qtyFmt(r.used), c: qtyFmt(r.returned) })}
      </Text>
      {onUse && !open && r.qty > 0 && (
        <View style={{ marginTop: 10 }}>
          <Button title={t("Sarfladim")} kind="soft" compact icon="remove-circle-outline" onPress={() => setOpen(true)} />
        </View>
      )}
      {onUse && open && (
        <View style={{ marginTop: 10, gap: 8 }}>
          <View style={s.inputRow}>
            <TextInput value={val} onChangeText={setVal} keyboardType="decimal-pad" autoFocus placeholder={t("Miqdor")}
              placeholderTextColor={c.muted} style={s.input} accessibilityLabel={t("Miqdor")} />
            <Text style={ty.small}>{r.unit}</Text>
          </View>
          {n > r.qty && <Text style={[ty.small, { color: c.danger }]}>{t("Qoldiqdan ortiq kiritib bo'lmaydi")}</Text>}
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <View style={{ flex: 1 }}><Button title={t("Bekor")} kind="outline" compact onPress={() => { setOpen(false); setVal(''); }} /></View>
            <View style={{ flex: 1 }}><Button title={t("Saqlash")} compact busy={busy} disabled={bad} onPress={() => { void save(); }} /></View>
          </View>
        </View>
      )}
    </View>
  );
}

/** Xodim: o'ziga berilgan tovarlar va "Sarfladim" */
export function MyStock({ businessId, rows, error, reload }: {
  businessId: number; rows: StaffStockRow[] | null; error: string | null; reload: () => Promise<void>;
}) {
  const ty = useType();
  const { c } = useTheme();
  const use = async (r: StaffStockRow, qty: number) => {
    try {
      await api(`/businesses/${businessId}/staff-stock`, { method: 'POST', body: { kind: 'usage', product_id: r.product_id, qty } });
      await reload();
    } catch (e) {
      Alert.alert(t("Saqlab bo'lmadi"), e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
      throw e;
    }
  };
  if (error === 'forbidden') {
    return <EmptyState icon="lock-closed-outline" title={t("Ruxsat yo'q")} text={t("Ombor moduli yoqilmagan")} />;
  }
  if (error) return <EmptyState icon="cloud-offline-outline" title={t("Yuklab bo'lmadi")} text={error} action={t("Qayta urinish")} onAction={() => { void reload(); }} />;
  if (rows && rows.length === 0) {
    return <EmptyState icon="cube-outline" title={t("Sizga hali tovar berilmagan")} text={t("Administrator ombordan tovar bersa, shu yerda ko'rinadi")} />;
  }
  const low = (rows ?? []).filter((r) => r.is_low).length;
  return (
    <View style={{ marginTop: 14 }}>
      {low > 0 && (
        <Text style={[ty.small, { color: c.warning, fontWeight: '700', marginBottom: 10 }]}>
          {t("{a} ta tovar kam qoldi — administratorga ayting", { a: low })}
        </Text>
      )}
      {(rows ?? []).map((r, i) => (
        <FadeIn key={r.product_id} delay={Math.min(i, 8) * 30}><Row r={r} showMember={false} onUse={use} /></FadeIn>
      ))}
    </View>
  );
}

/** Direktor / administrator: xodimlardagi qoldiq (berish va qaytarish — veb-panelda) */
export function StaffStockList({ rows, error }: { rows: StaffStockRow[] | null; error: string | null }) {
  const ty = useType();
  const s = useStyles();
  const { c } = useTheme();
  const [member, setMember] = useState<number | null>(null);
  if (error) return <EmptyState icon="cloud-offline-outline" title={t("Yuklab bo'lmadi")} text={error === 'forbidden' ? t("Ruxsat yo'q") : error} />;
  if (rows && rows.length === 0) {
    return <EmptyState icon="people-outline" title={t("Xodimlarga hali tovar berilmagan")} text={t("Tovar berish — veb-panelda: Ombor → Kirim-chiqim → Xodimga berish")} />;
  }
  const people = [...new Map((rows ?? []).map((r) => [r.member_id, r.member_name])).entries()];
  const shown = (rows ?? []).filter((r) => member === null || r.member_id === member);
  return (
    <View style={{ marginTop: 12 }}>
      <View style={s.filters}>
        {[[null, t("Hammasi")] as const, ...people].map(([id, name]) => (
          <Pressable key={String(id)} onPress={() => setMember(id)} accessibilityRole="button" accessibilityState={{ selected: member === id }}
            style={[s.chip, member === id && { backgroundColor: c.text, borderColor: c.text }]}>
            <Text style={[ty.small, { fontWeight: '600', color: member === id ? c.bg : c.text }]} numberOfLines={1}>{name}</Text>
          </Pressable>
        ))}
      </View>
      <View style={{ marginTop: 12 }}>
        {shown.map((r, i) => (
          <FadeIn key={`${r.member_id}-${r.product_id}`} delay={Math.min(i, 8) * 30}><Row r={r} showMember={member === null} /></FadeIn>
        ))}
      </View>
    </View>
  );
}

const useStyles = makeStyles((c) => ({
  card: { padding: 14, borderRadius: 20, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line, marginBottom: 10 },
  meta: { marginTop: 8, paddingTop: 8, borderTopWidth: 1, borderTopColor: c.line, fontSize: 12 },
  inputRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 14, height: 46, borderRadius: 14,
    backgroundColor: c.bg, borderWidth: 1, borderColor: c.line },
  input: { flex: 1, fontSize: 16, color: c.text },
  filters: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
  chip: { paddingHorizontal: 14, height: 36, borderRadius: 18, borderWidth: 1, borderColor: c.line, backgroundColor: c.surface,
    alignItems: 'center', justifyContent: 'center', maxWidth: 200 },
}));
