// Xodim kabineti: profil — ism, muassasa(lar) va lavozim, eslatmalar/ovoz, Face ID, til, mavzu, chiqish.
// Parolni xodimning o'zi almashtirmaydi (server: password_managed) — rahbar panelda beradi. Direktor o'zi almashtiradi.
import { useRouter } from 'expo-router';
import { ReactNode, useEffect, useState } from 'react';
import { Alert, Linking, Pressable, ScrollView, Switch, Text, View } from 'react-native';

import { useAuth } from '../../src/auth';
import { bioCheck, bioKind, bioLockEnabled, setBioAsked, setBioLock } from '../../src/biometric';
import { getLang, t } from '../../src/i18n';
import { chooseLanguage, LANG_NAMES } from '../../src/LangSwitch';
import { StaffAlertsRows } from '../../src/StaffAlerts';
import { clearStaffBusiness, membershipTitle, ROLE_NAMES } from '../../src/staffBusiness';
import { Avatar, Icon, IconName, makeStyles, useTabSpace, useTheme, useTopInset, useType } from '../../src/ui';

function Row({ icon, label, value, onPress, right, danger }: {
  icon: IconName; label: string; value?: string; onPress?: () => void; right?: ReactNode; danger?: boolean;
}) {
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  return (
    <Pressable onPress={onPress} disabled={!onPress} style={s.row} accessibilityRole={onPress ? 'button' : undefined}>
      <View style={[s.rowIcon, danger && { backgroundColor: c.dangerSoft }]}>
        <Icon name={icon} size={19} color={danger ? c.danger : c.accent} />
      </View>
      <Text style={[ty.body, { flex: 1, fontWeight: '600' }, danger && { color: c.danger }]}>{label}</Text>
      {value && <Text style={ty.small}>{value}</Text>}
      {right ?? (!danger && onPress && <Icon name="chevron-forward" size={18} color={c.muted} />)}
    </Pressable>
  );
}

export default function StaffProfile() {
  const { me, signOut } = useAuth();
  const router = useRouter();
  const top = useTopInset(12);
  const tabSpace = useTabSpace();
  const { c, dark } = useTheme();
  const s = useStyles();
  const ty = useType();
  const [bio, setBio] = useState<'face' | 'finger' | null>(null);
  const [lock, setLock] = useState(bioLockEnabled);
  const user = me?.user;
  const owner = !!me?.memberships?.some((m) => m.role === 'owner');       // direktor parolini o'zi almashtiradi (sql/091)

  useEffect(() => { bioKind().then(setBio); }, []);

  const toggleLock = async (on: boolean) => {
    if (on && !(await bioCheck())) return;
    setLock(on);
    await setBioLock(on);
    await setBioAsked();
  };

  const logout = () => Alert.alert(t("Hisobdan chiqasizmi?"), t("Keyingi safar Telegram orqali yoki login va parol bilan kirasiz."), [
    { text: t("Yo'q"), style: 'cancel' },
    { text: t("Chiqish"), style: 'destructive', onPress: () => { void clearStaffBusiness().then(signOut); } },
  ]);

  return (
    <ScrollView style={{ flex: 1, backgroundColor: c.bg }} contentContainerStyle={{ paddingTop: top, paddingBottom: tabSpace, paddingHorizontal: 16 }}>
      <Text style={ty.display}>{t("Profil")}</Text>

      <View style={s.card}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14 }}>
          <Avatar name={user?.full_name || '?'} size={64} />
          <View style={{ flex: 1 }}>
            <Text style={ty.h2} numberOfLines={1}>{user?.full_name || t("Xodim")}</Text>
            <Text style={ty.small}>{user?.phone}</Text>
          </View>
        </View>
        {(me?.memberships ?? []).map((m) => (
          <View key={m.member_id} style={s.member}>
            <Icon name="business-outline" size={18} color={c.accent} />
            <View style={{ flex: 1 }}>
              <Text style={[ty.body, { fontWeight: '700' }]} numberOfLines={1}>{membershipTitle(m)}</Text>
              <Text style={ty.small}>{m.title || ROLE_NAMES[m.role] || m.role}</Text>
            </View>
          </View>
        ))}
      </View>

      {/* Yangi bron xabari ekran o'chiq bo'lsa ham kelishi uchun kanallar (TZ 2026-12-11) */}
      <View style={s.group}>
        <StaffAlertsRows Row={Row} />
      </View>

      <View style={s.group}>
        <Row icon="alarm-outline" label={t("Eslatmalar va ovoz")} onPress={() => router.push('/settings')} />
        {bio && (
          <Row icon={bio === 'face' ? 'scan-outline' : 'finger-print-outline'}
            label={bio === 'face' ? t("Face ID bilan kirish") : t("Barmoq izi bilan kirish")}
            right={<Switch value={lock} trackColor={{ true: c.accent }} onValueChange={(on) => { void toggleLock(on); }} />} />
        )}
        <Row icon={dark ? 'moon-outline' : 'sunny-outline'} label={t("Mavzu")} value={dark ? t("Tungi") : t("Kunduzgi")}
          onPress={() => router.push('/settings')} />
        <Row icon="language-outline" label={t("Til")} value={LANG_NAMES[getLang()]} onPress={chooseLanguage} />
      </View>

      <View style={s.group}>
        <Row icon="desktop-outline" label={t("Veb-panelni ochish")}
          onPress={() => { Linking.openURL('https://www.chronix.uz').catch(() => {}); }} />
        <Row icon="shield-checkmark-outline" label={t("Maxfiylik siyosati")}
          onPress={() => { Linking.openURL('https://chronix.uz/privacy').catch(() => {}); }} />
      </View>

      <View style={s.group}>
        {owner && <Row icon="lock-closed-outline" label={t("Parolni almashtirish")} onPress={() => router.push('/change-password')} />}
        <Row icon="log-out-outline" label={t("Chiqish")} danger onPress={logout} />
      </View>
      {!owner && (
        <Text style={[ty.small, { textAlign: 'center', marginTop: 16 }]}>
          {t("Parolni rahbaringiz panelda o'zgartiradi.")}
        </Text>
      )}
    </ScrollView>
  );
}

const useStyles = makeStyles((c) => ({
  card: { marginTop: 16, padding: 18, borderRadius: 26, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line, gap: 14 },
  member: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 12, borderRadius: 16, backgroundColor: c.surface2 },
  group: { marginTop: 16, borderRadius: 22, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line, paddingHorizontal: 14 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 13 },
  rowIcon: { width: 36, height: 36, borderRadius: 11, backgroundColor: c.accentSoft, alignItems: 'center', justifyContent: 'center' },
}));
