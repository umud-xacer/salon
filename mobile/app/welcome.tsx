// Birinchi ochilish (va "Chiqish"dan keyin): "Men mijozman" yoki "Men xodimman".
// Tanlov qurilmada saqlanadi (src/role.ts); keyingi ochilishlarda bu ekran chiqmaydi.
import { useRouter } from 'expo-router';
import { Image, ScrollView, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { track } from '../src/analytics';
import { useAuth } from '../src/auth';
import { t } from '../src/i18n';
import { LangSwitch } from '../src/LangSwitch';
import type { Role } from '../src/role';
import { FadeIn, Icon, IconName, makeStyles, Pressy, useTheme, useTopInset, useType } from '../src/ui';

export default function Welcome() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const top = useTopInset(16);
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const { chooseRole } = useAuth();

  const pick = async (role: Role) => {
    track('role_pick', { role });
    if (role === 'client') {
      await chooseRole('client');
      router.replace('/');                                           // mijoz ilovani kirmasdan ham ko'ra oladi
      router.push({ pathname: '/login', params: { tab: 'register' } });
    } else {
      router.push('/staff-login');                                   // rol faqat muvaffaqiyatli kirishdan keyin saqlanadi
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <View style={[s.blob, { backgroundColor: c.accentSoft }]} />
      <ScrollView contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 24, paddingTop: top, paddingBottom: insets.bottom + 24 }}>
        <LangSwitch />

        <FadeIn style={s.brand}>
          <View style={s.logo}>
            <Image source={require('../assets/brand/ring.png')} style={{ width: 56, height: 56 }} resizeMode="contain" />
          </View>
          <Text style={ty.display}>{t("Chronix'ga xush kelibsiz!")}</Text>
          <Text style={[ty.body, { color: c.muted }]}>{t("Davom etish uchun o'z yo'nalishingizni tanlang")}</Text>
        </FadeIn>

        <View style={{ gap: 14 }}>
          <FadeIn delay={80}>
            <RoleCard icon="person-outline" title={t("Men mijozman")} accent
              text={t("Xizmatlarga yozilish, salon va klinikalarni xaritadan topish, bronlaringizni boshqarish")}
              onPress={() => { void pick('client'); }} />
          </FadeIn>
          <FadeIn delay={160}>
            <RoleCard icon="briefcase-outline" title={t("Men xodimman")}
              text={t("Ish jadvali, mijozlar bronlari va xizmat ko'rsatish jarayonini boshqarish")}
              onPress={() => { void pick('staff'); }} />
          </FadeIn>
        </View>

        <Text style={[ty.small, { textAlign: 'center', marginTop: 'auto', paddingTop: 28 }]}>
          {t("Chronix · Vaqtingiz – bizning ustuvorligimiz")}
        </Text>
      </ScrollView>
    </View>
  );
}

function RoleCard({ icon, title, text, onPress, accent }: {
  icon: IconName; title: string; text: string; onPress: () => void; accent?: boolean;
}) {
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  return (
    <Pressy onPress={onPress} style={[s.card, accent && { borderColor: c.accent }]} accessibilityRole="button" accessibilityLabel={title}>
      <View style={[s.icon, { backgroundColor: accent ? c.accent : c.surface2 }]}>
        <Icon name={icon} size={28} color={accent ? c.onAccent : c.text} />
      </View>
      <View style={{ flex: 1, gap: 4 }}>
        <Text style={ty.h2}>{title}</Text>
        <Text style={[ty.small, { lineHeight: 19 }]}>{text}</Text>
      </View>
      <Icon name="chevron-forward" size={22} color={c.muted} />
    </Pressy>
  );
}

const useStyles = makeStyles((c) => ({
  blob: { position: 'absolute', width: 420, height: 420, borderRadius: 210, right: -200, top: -160 },
  brand: { gap: 10, paddingTop: 40, paddingBottom: 34 },
  logo: { width: 84, height: 84, borderRadius: 26, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line,
    alignItems: 'center', justifyContent: 'center', marginBottom: 12 },
  card: {
    flexDirection: 'row', alignItems: 'center', gap: 16, padding: 18, borderRadius: 26, borderWidth: 2,
    borderColor: c.line, backgroundColor: c.surface,
  },
  icon: { width: 58, height: 58, borderRadius: 18, alignItems: 'center', justifyContent: 'center' },
}));
