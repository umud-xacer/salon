// Xodimga bron xabari telefon uyqu/fon holatida ham yetsin (TZ 2026-12-11).
// Ikki kanal: telefon push'i (Android'da Firebase ulanmaguncha ishlamaydi) va Telegram (Telegram ilovasining o'z
// push'i — ekran o'chiq bo'lsa ham keladi). Xodim Telegram'ini bir bosishda ulaydi: server bir martalik havola beradi,
// bot ochilib "Start" bosilsa — ulandi (raqam yuborish shart emas).
import { useFocusEffect } from 'expo-router';
import { ReactNode, useCallback, useEffect, useState } from 'react';
import { Alert, AppState, Linking, Platform, Pressable, Text, View } from 'react-native';

import { api, ApiError } from './api';
import { t } from './i18n';
import { pushStatus } from './notifications';
import { Icon, IconName, makeStyles, useTheme, useType } from './ui';

type TgStatus = { linked: boolean; available: boolean };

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

/** Android: batareya tejash Chronix'ni uxlatmasin (Honor/Xiaomi kabi telefonlarda push kechikadi) */
export function openBatterySettings() {
  if (Platform.OS !== 'android') return;
  Linking.sendIntent('android.settings.IGNORE_BATTERY_OPTIMIZATION_SETTINGS')
    .catch(() => Linking.openSettings().catch(() => {}));
}

/** Bronlar ekrani tepasida: Telegram ulanmagan bo'lsa — qisqa ogohlantirish va "Ulash" tugmasi */
export function StaffAlertsBanner() {
  const { st } = useTelegramStatus();
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  if (!st || st.linked || !st.available) return null;
  return (
    <Pressable style={s.banner} onPress={() => { void linkTelegram(); }} accessibilityRole="button">
      <Icon name="paper-plane-outline" size={20} color={c.accent} />
      <View style={{ flex: 1 }}>
        <Text style={[ty.body, { fontWeight: '700' }]}>{t("Bron xabarlarini Telegram'da oling")}</Text>
        <Text style={ty.small}>
          {pushStatus === 'ok'
            ? t("Telefon ekrani o'chiq yoki ilova yopiq bo'lsa ham yangi bron haqida darhol bilasiz.")
            : t("Bu telefonda bildirishnoma ishlamayapti — yangi bron haqida faqat Telegram orqali darhol bilasiz.")}
        </Text>
      </View>
      <Text style={[ty.body, { color: c.accent, fontWeight: '700' }]}>{t("Ulash")}</Text>
    </Pressable>
  );
}

/** Profil: bildirishnoma kanallari holati */
export function StaffAlertsRows({ Row }: {
  Row: (p: { icon: IconName; label: string; value?: string; onPress?: () => void }) => ReactNode;
}) {
  const { st } = useTelegramStatus();
  const push = pushStatus === 'ok' ? t("Ishlayapti") : pushStatus === 'denied' ? t("Ruxsat berilmagan") : t("Ishlamayapti");
  return (
    <>
      {st?.available !== false && (
        <Row icon="paper-plane-outline" label={t("Telegram bildirishnomalari")}
          value={st?.linked ? t("Ulangan") : t("Ulash")} onPress={() => { void linkTelegram(); }} />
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
