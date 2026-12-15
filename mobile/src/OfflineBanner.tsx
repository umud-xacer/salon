// "Internet aloqasi yo'q" paneli (TZ 2026-12-15). Ekran pastida, tizim tugmalari ustida turadi va ilova mazmunini
// yuqoriga suradi: tab menyu, "Tasdiqlash"/"Bekor qilish" kabi tugmalar va status bar bilan ustma-ust tushmaydi.
// Ichkaridagi ekranlar uchun pastki xavfsiz masofa 0 qilinadi — o'sha joyni panel o'zi egallaydi.
// Aloqa tiklansa — qisqa yashil "Aloqa tiklandi" va panel o'zi yo'qoladi; ochiq ekran ma'lumoti yangilanadi.
import { ReactNode, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Animated, Pressable, Text, View } from 'react-native';
import { SafeAreaInsetsContext, useSafeAreaInsets } from 'react-native-safe-area-context';

import { checkNow, useConnection } from './connection';
import { t } from './i18n';
import { Icon, useTheme } from './ui';

const RESTORED_MS = 2200;

export function ConnectionArea({ children }: { children: ReactNode }) {
  const conn = useConnection();
  const insets = useSafeAreaInsets();
  const [restored, setRestored] = useState(false);

  useEffect(() => {
    if (!conn.restoredAt) return;
    setRestored(true);
    const timer = setTimeout(() => setRestored(false), RESTORED_MS);
    return () => clearTimeout(timer);
  }, [conn.restoredAt]);

  const visible = conn.offline || restored;
  return (
    <View style={{ flex: 1 }}>
      <SafeAreaInsetsContext.Provider value={visible ? { ...insets, bottom: 0 } : insets}>
        <View style={{ flex: 1 }}>{children}</View>
      </SafeAreaInsetsContext.Provider>
      {visible && <Bar offline={conn.offline} checking={conn.checking} bottom={insets.bottom} />}
    </View>
  );
}

function Bar({ offline, checking, bottom }: { offline: boolean; checking: boolean; bottom: number }) {
  const { c } = useTheme();
  const [still, setStill] = useState(false);          // "Qayta urinish" bosildi, lekin aloqa hali yo'q
  const rise = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    Animated.timing(rise, { toValue: 1, duration: 220, useNativeDriver: true }).start();
  }, [rise]);
  useEffect(() => {
    if (!still) return;
    const timer = setTimeout(() => setStill(false), 2500);
    return () => clearTimeout(timer);
  }, [still]);

  const retry = async () => {
    setStill(false);
    if (!(await checkNow())) setStill(true);
  };

  const bg = offline ? c.text : c.success;
  const fg = offline ? c.bg : '#FFFFFF';
  return (
    <Animated.View accessibilityRole="alert" accessibilityLiveRegion="polite"
      style={{
        backgroundColor: bg, paddingTop: 10, paddingBottom: bottom + 10, paddingHorizontal: 16,
        flexDirection: 'row', alignItems: 'center', gap: 12,
        opacity: rise, transform: [{ translateY: rise.interpolate({ inputRange: [0, 1], outputRange: [16, 0] }) }],
      }}>
      <View style={{ width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center',
        backgroundColor: offline ? 'rgba(127,127,127,0.22)' : 'rgba(255,255,255,0.2)' }}>
        <Icon name={offline ? 'cloud-offline-outline' : 'cloud-done-outline'} size={19} color={fg} />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={{ color: fg, fontWeight: '800', fontSize: 14 }} numberOfLines={1}>
          {offline ? t("Internet aloqasi yo'q") : t("Aloqa tiklandi")}
        </Text>
        {offline && (
          <Text style={{ color: fg, opacity: 0.75, fontSize: 12, marginTop: 1 }} numberOfLines={2}>
            {still ? t("Hali aloqa yo'q. Internetni tekshiring.") : t("Aloqa tiklanishi bilan ma'lumotlar o'zi yangilanadi")}
          </Text>
        )}
      </View>
      {offline && (
        <Pressable onPress={() => { void retry(); }} disabled={checking} accessibilityRole="button"
          accessibilityLabel={t("Qayta urinish")} accessibilityState={{ busy: checking }} hitSlop={6}
          style={{ minWidth: 104, height: 36, paddingHorizontal: 14, borderRadius: 18, alignItems: 'center', justifyContent: 'center',
            borderWidth: 1.5, borderColor: fg }}>
          {checking ? <ActivityIndicator size="small" color={fg} />
            : <Text style={{ color: fg, fontWeight: '800', fontSize: 13 }} numberOfLines={1}>{t("Qayta urinish")}</Text>}
        </Pressable>
      )}
    </Animated.View>
  );
}
