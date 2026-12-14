// Xodimga bron xabari telefon uyqu/fon holatida ham yetsin (TZ 2026-12-11).
// Ikki kanal: telefon push'i (Android'da Firebase ulanmaguncha ishlamaydi) va Telegram (Telegram ilovasining o'z
// push'i — ekran o'chiq bo'lsa ham keladi). Xodim Telegram'ini bir bosishda ulaydi: server bir martalik havola beradi,
// bot raqamni so'raydi va u Chronix profilidagi raqam bilan mos kelsagina ulanadi (TZ 2026-12-12).
import { useFocusEffect } from 'expo-router';
import { ReactNode, useCallback, useEffect, useState } from 'react';
import { Alert, AppState, Linking, Platform, Pressable, Text, View } from 'react-native';

import { api, ApiError } from './api';
import { t } from './i18n';
import { pushStatus } from './notifications';
import { Icon, IconName, makeStyles, useTheme, useType } from './ui';

type TgStatus = {
  linked: boolean; available: boolean;
  status?: 'off' | 'ok' | 'unverified' | 'mismatch';   // sql/082
  phone?: string;                                       // profil raqami — Telegram shu raqamda bo'lishi kerak
  telegram_phone?: string | null;                       // mos kelmagan Telegram raqami (yashirilgan)
};

/** Raqam mos emas (ulangan yoki oxirgi urinish) yoki hali tekshirilmagan */
const isWrong = (st: TgStatus) => st.status !== 'ok' && !!st.telegram_phone;
const isUnverified = (st: TgStatus) => st.status === 'unverified';

export function useTelegramStatus() {
  const [st, setSt] = useState<TgStatus | null>(null);
  const load = useCallback(() => { api<TgStatus>('/me/telegram').then(setSt).catch(() => {}); }, []);
  useFocusEffect(load);
  // Bot'dan ilovaga qaytganda holat yangilansin
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => { if (s === 'active') load(); });
    return () => sub.remove();
  }, [load]);
  return { st, reload: load };
}

export async function linkTelegram() {
  try {
    const { url } = await api<{ url: string }>('/me/telegram-link', { method: 'POST' });
    await Linking.openURL(url);
  } catch (e) {
    Alert.alert(t("Telegram'ni ulab bo'lmadi"), e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
  }
}

async function unlinkTelegram(reload: () => void) {
  try {
    await api('/me/telegram', { method: 'DELETE' });
    reload();
  } catch (e) {
    Alert.alert(t("Telegram'ni uzib bo'lmadi"), e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
  }
}

/** Holat, qaysi raqam kutilayotgani va tuzatish yo'li; tugmalar: ulash/tasdiqlash, uzish */
function telegramDialog(st: TgStatus, reload: () => void) {
  const phone = st.phone ?? '';
  const ok = st.status === 'ok';
  const wrong = isWrong(st);
  const title = ok ? t("Telegram ulangan")
    : wrong ? (st.status === 'mismatch' ? t("Boshqa raqamli Telegram ulangan") : t("Telegram ulanmadi: raqamlar mos kelmadi"))
    : isUnverified(st) ? t("Telegram raqamini tasdiqlang") : t("Telegram'ni ulash");
  const body = ok ? t("Raqam tasdiqlangan: {a}. Bron xabarlari shu Telegram'ga keladi.", { a: phone })
    : [
        wrong && t("Telegram raqami: {a}", { a: st.telegram_phone ?? '' }),
        wrong && t("Chronix profilidagi raqam: {a}", { a: phone }),
        t("Telegram'da {a} raqamli akkauntga o'ting, keyin bot'da «Raqamni yuborish» tugmasini bosing.", { a: phone }),
      ].filter(Boolean).join('\n');
  Alert.alert(title, body, [
    { text: t("Yopish"), style: 'cancel' },
    ...(st.status !== 'off' ? [{ text: t("Telegram'ni uzish"), style: 'destructive' as const, onPress: () => { void unlinkTelegram(reload); } }] : []),
    ...(!ok ? [{ text: isUnverified(st) ? t("Raqamni tasdiqlash") : t("Ulash"), onPress: () => { void linkTelegram(); } }] : []),
  ]);
}

/** Android: batareya tejash Chronix'ni uxlatmasin (Honor/Xiaomi kabi telefonlarda push kechikadi) */
export function openBatterySettings() {
  if (Platform.OS !== 'android') return;
  Linking.sendIntent('android.settings.IGNORE_BATTERY_OPTIMIZATION_SETTINGS')
    .catch(() => Linking.openSettings().catch(() => {}));
}

/** Bronlar ekrani tepasida: Telegram ulanmagan bo'lsa — qisqa ogohlantirish va "Ulash" tugmasi */
export function StaffAlertsBanner() {
  const { st, reload } = useTelegramStatus();
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  if (!st || !st.available) return null;
  const wrong = isWrong(st);
  const warn = wrong || isUnverified(st);
  if (st.linked && !warn) return null;
  return (
    <Pressable style={[s.banner, warn && { backgroundColor: c.warningSoft }]} onPress={() => telegramDialog(st, reload)} accessibilityRole="button">
      <Icon name={warn ? 'warning-outline' : 'paper-plane-outline'} size={20} color={warn ? c.warning : c.accent} />
      <View style={{ flex: 1 }}>
        <Text style={[ty.body, { fontWeight: '700' }]}>
          {wrong ? t("Telegram raqami mos emas") : warn ? t("Telegram raqamini tasdiqlang") : t("Bron xabarlarini Telegram'da oling")}
        </Text>
        <Text style={ty.small}>
          {warn
            ? t("Xabarlar to'g'ri kelishi uchun {a} raqamli Telegram'ni ulang.", { a: st.phone ?? '' })
            : pushStatus === 'ok'
            ? t("Telefon ekrani o'chiq yoki ilova yopiq bo'lsa ham yangi bron haqida darhol bilasiz.")
            : t("Ilova yopiq bo'lsa, yangi bron haqida faqat Telegram orqali bilasiz. Keyingi safar parolsiz ham kirasiz.")}
        </Text>
      </View>
      <Text style={[ty.body, { color: c.accent, fontWeight: '700' }]}>{warn ? t("Tuzatish") : t("Ulash")}</Text>
    </Pressable>
  );
}

/** Profil: bildirishnoma kanallari holati */
export function StaffAlertsRows({ Row }: {
  Row: (p: { icon: IconName; label: string; value?: string; onPress?: () => void }) => ReactNode;
}) {
  const { st, reload } = useTelegramStatus();
  const push = pushStatus === 'ok' ? t("Ishlayapti") : pushStatus === 'denied' ? t("Ruxsat berilmagan") : t("Faqat ilova ochiq payti");
  return (
    <>
      {st?.available !== false && (
        <Row icon="paper-plane-outline" label={t("Telegram bildirishnomalari")}
          value={st && isWrong(st) ? t("Raqam mos emas") : st && isUnverified(st) ? t("Raqamni tasdiqlang") : st?.linked ? t("Ulangan") : t("Ulash")}
          onPress={() => { if (st) telegramDialog(st, reload); else void linkTelegram(); }} />
      )}
      <Row icon="notifications-outline" label={t("Telefon bildirishnomalari")} value={push}
        onPress={pushStatus === 'denied' ? () => { Linking.openSettings().catch(() => {}); } : undefined} />
      {Platform.OS === 'android' && (
        <Row icon="battery-charging-outline" label={t("Batareya tejashdan chiqarish")} onPress={openBatterySettings} />
      )}
    </>
  );
}

const useStyles = makeStyles((c) => ({
  banner: { flexDirection: 'row', alignItems: 'center', gap: 12, marginTop: 14, padding: 14, borderRadius: 18,
            backgroundColor: c.accentSoft, borderWidth: 1, borderColor: c.line },
}));
