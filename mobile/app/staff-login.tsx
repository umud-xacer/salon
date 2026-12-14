// "Men xodimman": login (telefon raqam) + parol. Ommaviy ro'yxatdan o'tish yo'q — xodim hisobini direktor/admin
// panelda ochadi. Kirgach server rolni tekshiradi: muassasa a'zosi bo'lmasa sessiya saqlanmaydi.
import { useRouter } from 'expo-router';
import { useEffect, useState } from 'react';
import { KeyboardAvoidingView, Linking, Platform, Pressable, ScrollView, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { api, ApiError, clearTokens, LoginOut, Me, PasswordLoginOut, saveTokens } from '../src/api';
import { useAuth } from '../src/auth';
import { t } from '../src/i18n';
import { LangSwitch } from '../src/LangSwitch';
import { loadLoginMethods } from '../src/socialAuth';
import { Button, ErrorText, Field, formatPhone, Icon, IconButton, makeStyles, phoneReady, Pressy, useTheme, useTopInset, useType } from '../src/ui';

const PANEL_URL = 'https://chronix.uz/biznes';

export default function StaffLogin() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const top = useTopInset(16);
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const { signIn, chooseRole } = useAuth();
  const [cc, setCc] = useState('998');
  const [digits, setDigits] = useState('');
  const [password, setPassword] = useState('');
  const [focus, setFocus] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [telegram, setTelegram] = useState(false);         // server boti yoqiq bo'lsagina tugma chiqadi
  useEffect(() => { loadLoginMethods().then(({ methods }) => setTelegram(methods.telegram)); }, []);
  const uz = cc === '998';
  const ready = phoneReady(cc, digits) && password.length > 0;

  const back = () => {
    void chooseRole(null);
    if (router.canGoBack()) router.back();
    else router.replace('/welcome');
  };

  const toClient = async () => {
    await chooseRole('client');
    router.replace('/');
  };

  const login = async () => {
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api<PasswordLoginOut>('/auth/login', { method: 'POST', body: { phone: `+${cc}${digits}`, password } });
      if (!('access_token' in r)) {
        throw new ApiError(403, 'superadmin', t("Super Admin mobil ilovaga kirmaydi. Boshqaruv panelidan foydalaning."));
      }
      // Rol himoyasi: avval tokenlar bilan /auth/me — faqat muassasa a'zosi xodim kabinetiga kiradi
      await saveTokens(r);
      const me = await api<Me>('/auth/me').catch(async (e) => { await clearTokens(); throw e; });
      if (me.workspace !== 'business') {
        await api('/auth/logout', { method: 'POST', body: { refresh_token: r.refresh_token } }).catch(() => {});
        await clearTokens();
        throw new ApiError(403, 'not_staff', t("Bu raqam hech bir muassasada xodim sifatida ro'yxatda yo'q. Mijoz bo'lsangiz, «Men mijozman» ni tanlang."));
      }
      await signIn(r as LoginOut, 'staff');           // Navigator rol himoyasi xodim kabinetini ochadi
    } catch (e) {
      if (e instanceof ApiError && e.code === 'invalid_credentials') setError(t("Login yoki parol noto'g'ri"));
      else setError(e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: c.bg }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <View style={[s.blob, { backgroundColor: c.surface2 }]} />
      <ScrollView contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 24, paddingTop: top, paddingBottom: insets.bottom + 24 }}
        keyboardShouldPersistTaps="handled">
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <IconButton icon="chevron-back" label={t("Orqaga")} onPress={back} />
          <LangSwitch />
        </View>

        <View style={s.brand}>
          <View style={s.badge}><Icon name="briefcase" size={30} color={c.onAccent} /></View>
          <Text style={ty.display}>{t("Xodimlar uchun kirish")}</Text>
          <Text style={[ty.body, { color: c.muted }]}>
            {t("Login va parolni muassasangiz direktori yoki administratori beradi.")}
          </Text>
        </View>

        <Text style={[ty.h3, { marginBottom: 10 }]}>{t("Login (telefon raqam)")}</Text>
        <View style={[s.phone, (focus || phoneReady(cc, digits)) && { borderColor: c.text }]}>
          <Text style={s.prefix}>+</Text>
          <TextInput value={cc} onChangeText={(x) => { setCc(x.replace(/\D/g, '').slice(0, 3)); setDigits(''); }}
            keyboardType="number-pad" maxLength={3} accessibilityLabel={t("Mamlakat kodi")}
            style={[s.prefix, { minWidth: 34, paddingVertical: 0 }]} />
          <View style={s.divider} />
          <TextInput value={uz ? formatPhone(digits) : digits}
            onChangeText={(x) => { setDigits(x.replace(/\D/g, '').slice(0, uz ? 9 : 13)); setError(null); }}
            keyboardType="phone-pad" placeholder={uz ? '90 123 45 67' : '916 123 45 67'} placeholderTextColor={c.muted}
            onFocus={() => setFocus(true)} onBlur={() => setFocus(false)} accessibilityLabel={t("Telefon raqam")}
            style={s.phoneInput} maxLength={13} autoComplete="tel" textContentType="telephoneNumber" />
        </View>

        <View style={{ marginTop: 14 }}>
          <Field label={t("Parol")} value={password} onChangeText={(x) => { setPassword(x); setError(null); }} secureTextEntry
            autoCapitalize="none" autoCorrect={false} textContentType="password" autoComplete="password"
            onSubmitEditing={login} returnKeyType="go" />
        </View>

        <ErrorText text={error} />
        <Button title={t("Kirish")} icon="log-in-outline" onPress={login} busy={busy} disabled={!ready} />

        {telegram && (
          <>
            <View style={s.or}>
              <View style={s.orLine} /><Text style={ty.small}>{t("yoki")}</Text><View style={s.orLine} />
            </View>
            <Pressy onPress={() => router.push({ pathname: '/telegram-wait', params: { staff: '1' } })} style={s.telegram}
              accessibilityRole="button">
              <Icon name="paper-plane" size={20} color="#FFFFFF" />
              <Text style={s.telegramText}>{t("Telegram orqali kirish")}</Text>
            </Pressy>
            <Text style={[ty.small, { textAlign: 'center', marginTop: 8 }]}>
              {t("Parolsiz: direktor qo'shgan raqamdagi Telegram bilan bir bosishda.")}
            </Text>
          </>
        )}

        <View style={s.note}>
          <Icon name="information-circle-outline" size={20} color={c.muted} />
          <Text style={[ty.small, { flex: 1, lineHeight: 19 }]}>
            {t("Parolni unutgan bo'lsangiz, rahbaringizga murojaat qiling — u panelda yangi parol beradi.")}{' '}
            {t("Direktor bo'lsangiz va muassasangiz hali ro'yxatda bo'lmasa:")}{' '}
            <Text style={{ color: c.accent, fontWeight: '700' }} onPress={() => { Linking.openURL(PANEL_URL).catch(() => {}); }}
              accessibilityRole="link">chronix.uz/biznes</Text>
          </Text>
        </View>

        <Pressable onPress={() => { void toClient(); }} hitSlop={6} style={{ alignItems: 'center', marginTop: 'auto', paddingTop: 24 }}
          accessibilityRole="button">
          <Text style={[ty.small, { color: c.text, fontWeight: '700' }]}>{t("Men mijozman — ilovaga o'tish")}</Text>
        </Pressable>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const useStyles = makeStyles((c) => ({
  blob: { position: 'absolute', width: 400, height: 400, borderRadius: 200, left: -190, top: -150 },
  brand: { gap: 10, paddingTop: 34, paddingBottom: 30 },
  badge: { width: 72, height: 72, borderRadius: 22, backgroundColor: c.accent, alignItems: 'center', justifyContent: 'center', marginBottom: 10 },
  phone: {
    flexDirection: 'row', alignItems: 'center', height: 58, paddingHorizontal: 18, borderRadius: 999, borderWidth: 1.5,
    borderColor: c.line, backgroundColor: c.bg,
  },
  prefix: { fontSize: 17, fontWeight: '600', color: c.text },
  divider: { width: 1, height: 24, backgroundColor: c.line, marginHorizontal: 14 },
  phoneInput: { flex: 1, minWidth: 0, fontSize: 17, fontWeight: '600', color: c.text, letterSpacing: 0.3 },
  or: { flexDirection: 'row', alignItems: 'center', gap: 12, marginVertical: 14 },
  orLine: { flex: 1, height: 1, backgroundColor: c.line },
  telegram: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10, height: 54, borderRadius: 999,
              backgroundColor: '#229ED9' },
  telegramText: { fontSize: 16, fontWeight: '700', color: '#FFFFFF' },
  note: { flexDirection: 'row', gap: 10, padding: 14, borderRadius: 16, backgroundColor: c.surface, marginTop: 18 },
}));
