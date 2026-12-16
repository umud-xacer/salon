// Yordam boti (TZ 2026-12-16): keng tarqalgan muammolar va yechimlar; ro'yxatda yo'q bo'lsa — foydalanuvchi o'zi yozadi.
// Murojaat Super Admin paneli va Telegram botiga tushadi; javob ("tuzatildi" / "qaytadan tekshiring") "Murojaatlarim"da
// va bildirishnoma (push) bilan keladi. Kirmagan foydalanuvchi: murojaat kaliti qurilmada (SecureStore).
import { MaterialCommunityIcons } from '@expo/vector-icons';
import Constants from 'expo-constants';
import * as Device from 'expo-device';
import { router } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, Text, TextInput, View } from 'react-native';

import { api, ApiError } from '../src/api';
import { useAuth } from '../src/auth';
import { t } from '../src/i18n';
import * as SecureStore from '../src/secure';
import { Badge, Button, Card, Chip, ErrorText, Icon, radius, ScreenScroll, useTheme, useType } from '../src/ui';

type Cat = 'map' | 'password' | 'signup' | 'push' | 'booking' | 'account' | 'payment' | 'feature' | 'other';
type Ticket = { id: number; category: Cat; message: string; status: 'new' | 'investigating' | 'fixed' | 'invalid' | 'closed';
  admin_note: string | null; created_at: string };
type View_ = { k: 'home' } | { k: 'topics' } | { k: 'bye' } | { k: 'topic'; i: number } | { k: 'form'; cat: Cat } | { k: 'sent' } | { k: 'list' };

const KEYS = 'chronix.support.keys';
const API_URL = process.env.EXPO_PUBLIC_API_URL ?? 'https://api.chronix.uz';

const TOPICS: { cat: Cat; title: string; steps: string[] }[] = [
  { cat: 'map', title: "Xaritada joyim ko'rinmayapti", steps: [
    "Telefon sozlamalari → Ilovalar → Chronix → Joylashuv — «Ilovadan foydalanganda» ruxsatini bering.",
    "Telefonda joylashuv (GPS) yoqilganini tekshiring.",
    "Qidiruv bo'limidagi xaritada joylashuv tugmasini bosing — atrofdagi salonlar sizga qarab saralanadi." ] },
  { cat: 'password', title: "Parol qabul qilinmayapti", steps: [
    "Parol kamida 8 belgidan iborat bo'lsin.",
    "Unda ingliz harflari (A-Z, a-z) va raqamlar (0-9) aralash bo'lsin — faqat harf yoki faqat raqam bo'lmaydi.",
    "Kirill yoki o'zbek kirill harflari (ж, ў, ғ...) ishlatilmaydi. Klaviatura tilini tekshiring.",
    "Parolni unutgan bo'lsangiz — ilovadagi «Parolni unutdim» orqali Telegram kodi bilan tiklang." ] },
  { cat: 'signup', title: "Muassasani ro'yxatdan o'tkazishda xato", steps: [
    "Telefon raqamni Telegram orqali tasdiqlang — tasdiq tugagach keyingi qadam ochiladi.",
    "Parol qoidasi: 8+ belgi, ingliz harflari va raqam aralash.",
    "Manzilni «Joriy manzilni aniqlash» bilan yoki qo'lda to'ldiring, viloyatni ro'yxatdan tanlang.",
    "Ariza yuborilgach Super Admin tasdiqlaydi — shundan so'ng 5 kunlik sinov boshlanadi." ] },
  { cat: 'push', title: "Bildirishnomalar kelmayapti", steps: [
    "Ilovani eng so'nggi versiyaga yangilang va bir marta qayta oching.",
    "Telefon sozlamalari → Ilovalar → Chronix → Bildirishnomalar — yoqilgan bo'lsin.",
    "Batareyani tejash rejimida Chronix'ni istisnolarga qo'shing (aks holda Android fonda xabarni ushlab qoladi).",
    "Ilovada hisobingizga kirgan bo'lishingiz kerak — xabarlar hisobga bog'lanadi." ] },
  { cat: 'booking', title: "Bron qilish yoki bekor qilish", steps: [
    "Salon sahifasida xizmat, usta va bo'sh vaqtni tanlang, so'ng «Bron qilish»ni bosing.",
    "Bronlaringiz «Bronlarim» bo'limida. Bekor qilish yoki vaqtni ko'chirish ham shu yerda.",
    "Boshlanishiga 10 daqiqadan kam qolgan bronni bekor qilib bo'lmaydi — salonga qo'ng'iroq qiling.",
    "Bo'sh vaqt ko'rinmasa — boshqa kun yoki boshqa ustani tanlab ko'ring." ] },
  { cat: 'account', title: "Kira olmayapman / kod kelmayapti", steps: [
    "Telefon raqamni +998 bilan to'liq kiriting.",
    "Tasdiqlash kodi Telegram orqali keladi — Telegram'da Chronix botini oching.",
    "Bir necha marta noto'g'ri urinishdan so'ng hisob qisqa vaqtga bloklanadi — 15 daqiqa kutib qayta urining.",
    "Google yoki Telegram bilan kirish tugmalaridan ham foydalanishingiz mumkin." ] },
];

const CATS: [Cat, string][] = [['push', "Bildirishnomalar"], ['map', "Xarita / joylashuv"], ['password', "Parol"],
  ['booking', "Bron"], ['account', "Hisob / kirish"], ['payment', "To'lov"], ['feature', "Yangi funksiya taklifi"], ['other', "Boshqa"]];

const STATUS: Record<Ticket['status'], [string, 'accent' | 'success' | 'warning' | 'danger' | 'hot']> = {
  new: ["Qabul qilindi", 'accent'], investigating: ["O'rganilmoqda", 'warning'], fixed: ["Tuzatildi", 'success'],
  invalid: ["Qayta tekshiring", 'danger'], closed: ["Yopilgan", 'accent'],
};

async function readKeys(): Promise<string[]> {
  try { return JSON.parse((await SecureStore.getItemAsync(KEYS)) || '[]'); } catch { return []; }
}

export default function Support() {
  const { me } = useAuth();
  const { c } = useTheme();
  const ty = useType();
  const [view, setView] = useState<View_>({ k: 'home' });
  const [helped, setHelped] = useState(false);
  const [tickets, setTickets] = useState<Ticket[] | null>(null);

  const load = useCallback(async () => {
    try {
      if (me) setTickets(await api<Ticket[]>('/support/tickets'));
      else {
        const keys = await readKeys();
        const r = keys.length ? await fetch(`${API_URL}/api/v1/support/guest-tickets`, { headers: { 'X-Support-Keys': keys.join(',') } }) : null;
        setTickets(r?.ok ? await r.json() : []);
      }
    } catch { setTickets([]); }
  }, [me]);
  useEffect(() => { void load(); }, [load]);

  const go = (v: View_) => { setView(v); setHelped(false); };
  const bubble = (text: string, mine = false) => (
    <View style={{ alignSelf: mine ? 'flex-end' : 'flex-start', maxWidth: '92%', backgroundColor: mine ? c.accent : c.surface,
      borderRadius: radius.lg, borderBottomRightRadius: mine ? 6 : radius.lg, borderBottomLeftRadius: mine ? radius.lg : 6,
      paddingHorizontal: 14, paddingVertical: 11, marginBottom: 10 }}>
      <Text style={[ty.body, { color: mine ? '#FFFFFF' : c.text, lineHeight: 21 }]}>{text}</Text>
    </View>
  );

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScreenScroll keyboardShouldPersistTaps="handled">
        {view.k !== 'home' && (
          <Pressable onPress={() => go(view.k === 'topic' ? { k: 'topics' } : { k: 'home' })} style={{ flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 12 }}>
            <Icon name="chevron-back" size={18} color={c.accent} /><Text style={[ty.body, { color: c.accent }]}>{t("Orqaga")}</Text>
          </Pressable>
        )}

        {view.k === 'home' && (
          <>
            <View style={{ alignItems: 'center', marginBottom: 12 }}><RobotBadge size={56} /></View>
            {bubble(t("Salom! Men Chronix yordamchisiman. Loyihamizda biror muammoga duch keldingizmi?"))}
            <View style={{ flexDirection: 'row', gap: 10, marginTop: 4 }}>
              <View style={{ flex: 1 }}><Button title={t("Ha")} onPress={() => go({ k: 'topics' })} /></View>
              <View style={{ flex: 1 }}><Button kind="soft" title={t("Yo'q")} onPress={() => go({ k: 'bye' })} /></View>
            </View>
            {(tickets?.length ?? 0) > 0 && (
              <View style={{ marginTop: 16 }}>
                <Button kind="soft" title={`${t("Murojaatlarim")} (${tickets!.length})`} onPress={() => go({ k: 'list' })} />
              </View>
            )}
          </>
        )}

        {view.k === 'bye' && (
          <>
            {bubble(t("Yo'q"), true)}
            {bubble(t("Juda yaxshi! 😊 Chronix bilan vaqtingiz xush o'tsin. Agar keyinroq biror savol yoki muammo chiqsa — pastki burchakdagi robotni bosing, men doim shu yerdaman."))}
            <View style={{ marginTop: 8, gap: 10 }}>
              <Button kind="soft" title={t("Baribir murojaat qilmoqchiman")} icon="create-outline" onPress={() => go({ k: 'topics' })} />
              <Button title={t("Oynani yopish")} onPress={() => router.back()} />
            </View>
          </>
        )}

        {view.k === 'topics' && (
          <>
            {bubble(t("Ha"), true)}
            {bubble(t("Tushunarli. Quyidagi keng tarqalgan muammolardan birini tanlang — yechimini darhol ko'rsataman."))}
            <View style={{ gap: 8, marginTop: 4 }}>
              {TOPICS.map((x, i) => (
                <Card key={x.cat} onPress={() => go({ k: 'topic', i })}
                  style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: 14 }}>
                  <Text style={[ty.body, { fontWeight: '600', flex: 1 }]}>{t(x.title)}</Text>
                  <Icon name="chevron-forward" size={18} color={c.muted} />
                </Card>
              ))}
            </View>
            <View style={{ marginTop: 16, gap: 10 }}>
              <Button title={t("Boshqa muammo — o'zim yozaman")} icon="create-outline" onPress={() => go({ k: 'form', cat: 'other' })} />
            </View>
          </>
        )}

        {view.k === 'topic' && (
          <>
            {bubble(t(TOPICS[view.i].title), true)}
            {bubble(TOPICS[view.i].steps.map((s, n) => `${n + 1}. ${t(s)}`).join('\n\n'))}
            {!helped ? (
              <>
                <Text style={[ty.small, { textAlign: 'center', marginVertical: 8 }]}>{t("Yordam berdimi?")}</Text>
                <View style={{ flexDirection: 'row', gap: 10 }}>
                  <View style={{ flex: 1 }}><Button kind="soft" title={t("Ha, hal bo'ldi")} icon="thumbs-up-outline" onPress={() => setHelped(true)} /></View>
                  <View style={{ flex: 1 }}><Button kind="soft" title={t("Yo'q, yozaman")} icon="thumbs-down-outline"
                    onPress={() => go({ k: 'form', cat: TOPICS[view.i].cat })} /></View>
                </View>
              </>
            ) : bubble(t("Ajoyib! Yana savol bo'lsa — shu yerdaman."))}
          </>
        )}

        {view.k === 'form' && <Form cat={view.cat} me={me ? { name: me.user.full_name ?? '', phone: me.user.phone } : null} onSent={async (key) => {
          if (key) await SecureStore.setItemAsync(KEYS, JSON.stringify([key, ...(await readKeys())].slice(0, 20)));
          await load();
          go({ k: 'sent' });
        }} />}

        {view.k === 'sent' && (
          <View style={{ alignItems: 'center', paddingVertical: 24, gap: 10 }}>
            <Icon name="checkmark-circle" size={56} color={c.success} />
            <Text style={[ty.h3, { textAlign: 'center' }]}>{t("Murojaatingiz qabul qilindi")}</Text>
            <Text style={[ty.small, { textAlign: 'center' }]}>{t("Jamoamiz ko'rib chiqadi. Javob «Murojaatlarim» bo'limida ko'rinadi.")}</Text>
            <Button kind="soft" title={t("Murojaatlarim")} onPress={() => go({ k: 'list' })} />
          </View>
        )}

        {view.k === 'list' && (
          <View style={{ gap: 10 }}>
            {tickets?.length === 0 && <Text style={[ty.small, { textAlign: 'center', marginTop: 24 }]}>{t("Hali murojaat yo'q")}</Text>}
            {(tickets ?? []).map((x) => (
              <Card key={x.id}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                  <Text style={ty.small}>#{x.id} · {new Date(x.created_at).toLocaleDateString()}</Text>
                  <Badge label={t(STATUS[x.status][0])} tone={STATUS[x.status][1]} />
                </View>
                <Text style={ty.body} numberOfLines={4}>{x.message}</Text>
                {(x.status === 'fixed' || x.status === 'invalid') && (
                  <View style={{ marginTop: 8, backgroundColor: c.surface, borderRadius: radius.md, padding: 10 }}>
                    <Text style={ty.body}>{x.status === 'fixed'
                      ? t("Siz xabar bergan muammo tuzatildi. Noqulaylik uchun uzr so'raymiz!")
                      : t("Muammo topilmadi. Iltimos, qaytadan tekshirib ko'ring.")}</Text>
                    {x.admin_note ? <Text style={[ty.small, { marginTop: 4 }]}>{x.admin_note}</Text> : null}
                  </View>
                )}
              </Card>
            ))}
          </View>
        )}
      </ScreenScroll>
    </KeyboardAvoidingView>
  );
}

/** Aylana robot ikonka — saytdagi bilan bir xil */
export function RobotBadge({ size = 40 }: { size?: number }) {
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: '#1f5bff', alignItems: 'center', justifyContent: 'center' }}>
      <MaterialCommunityIcons name="robot-happy-outline" size={Math.round(size * 0.55)} color="#FFFFFF" />
      <View style={{ position: 'absolute', right: 0, bottom: 1, width: size * 0.24, height: size * 0.24, borderRadius: size, backgroundColor: '#34d399', borderWidth: 2, borderColor: '#FFFFFF' }} />
    </View>
  );
}

type Whose = 'mine' | 'other' | 'me_person';
const WHOSE: [Whose, string][] = [['mine', "Mening akkauntimda"], ['other', "Boshqa akkauntda"], ['me_person', "Akkauntda emas — savol yoki qurilmamda"]];

function Form({ cat, me, onSent }: { cat: Cat; me: { name: string; phone: string } | null; onSent: (key: string | null) => Promise<void> }) {
  const guest = !me;
  const [whose, setWhose] = useState<Whose>('mine');
  const [about, setAbout] = useState('+998');
  const { c } = useTheme();
  const ty = useType();
  const [category, setCategory] = useState<Cat>(cat);
  const [message, setMessage] = useState('');
  const [contact, setContact] = useState(me?.phone ?? '+998');
  const askPhone = guest || whose === 'me_person';   // kirmagan yoki muammo foydalanuvchining o'zida — raqam so'raladi
  const digits = (v: string) => v.replace(/\D/g, '').length;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = { borderWidth: 1, borderColor: c.line, borderRadius: radius.md, padding: 12, color: c.text, backgroundColor: c.bg, fontSize: 16 } as const;

  const submit = async () => {
    if (message.trim().length < 5) return setError(t("Muammoni qisqacha yozing (kamida 5 belgi)"));
    if (askPhone && digits(contact) < 9) return setError(t("Javob berishimiz uchun telefon raqamingizni yozing"));
    if (!guest && whose === 'other' && digits(about) < 9) return setError(t("Muammo bo'lgan akkaunt telefon raqamini yozing"));
    setBusy(true); setError(null);
    const body = {
      platform: Platform.OS === 'ios' ? 'ios' : 'android', category, screen: 'Ilova', message: message.trim(),
      app_version: Constants.expoConfig?.version ?? null,
      device: [Device.manufacturer, Device.modelName, Device.osName && `${Device.osName} ${Device.osVersion ?? ''}`].filter(Boolean).join(' · ').slice(0, 120) || null,
      contact: askPhone ? contact.trim() : null, about_phone: !guest && whose === 'other' ? about.trim() : null,
    };
    try {
      const r = await api<{ id: number; key: string | null }>(guest ? '/support/guest-tickets' : '/support/tickets', { method: 'POST', body });
      await onSent(r.key);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 429 ? t("Juda ko'p murojaat yuborildi. Birozdan so'ng urinib ko'ring.")
        : e instanceof ApiError ? t(e.message) : t("Yuborib bo'lmadi. Internetni tekshiring."));
    } finally { setBusy(false); }
  };

  return (
    <View style={{ gap: 12 }}>
      <Text style={ty.body}>{t("Muammoni qisqa va aniq yozing: qaysi bo'limda, nima qildingiz va nima bo'ldi (xato matni bo'lsa — shuni ham).")}</Text>
      {me ? (
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: c.surface, borderRadius: radius.md, padding: 12 }}>
          <Icon name="person-circle-outline" size={22} color={c.accent} />
          <View style={{ flex: 1 }}>
            <Text style={ty.small}>{t("Murojaat shu akkauntga biriktiriladi")}</Text>
            <Text style={[ty.body, { fontWeight: '600' }]} numberOfLines={1}>{me.name || t("Ismsiz")} · {me.phone}</Text>
          </View>
        </View>
      ) : <Text style={ty.body}>{t("Siz tizimga kirmagansiz. Javob berishimiz uchun telefon raqamingizni qoldiring.")}</Text>}
      {me && (
        <>
          <Text style={[ty.small, { fontWeight: '600' }]}>{t("Muammo qayerda?")}</Text>
          {WHOSE.map(([v, l]) => (
            <Pressable key={v} onPress={() => setWhose(v)} accessibilityRole="radio" accessibilityState={{ checked: whose === v }}
              style={{ flexDirection: 'row', alignItems: 'center', gap: 10, borderWidth: 1, borderColor: whose === v ? c.accent : c.line,
                borderRadius: radius.md, padding: 12 }}>
              <Icon name={whose === v ? 'radio-button-on' : 'radio-button-off'} size={20} color={whose === v ? c.accent : c.muted} />
              <Text style={[ty.body, { flex: 1 }]}>{t(l)}</Text>
            </Pressable>
          ))}
          {whose === 'other' && (
            <>
              <Text style={[ty.small, { fontWeight: '600' }]}>{t("Muammo bo'lgan akkaunt telefoni")}</Text>
              <TextInput style={input} keyboardType="phone-pad" maxLength={20} value={about} onChangeText={setAbout} placeholder="+998" placeholderTextColor={c.muted} />
            </>
          )}
        </>
      )}
      <Text style={[ty.small, { fontWeight: '600' }]}>{t("Bo'lim")}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {CATS.map(([v, l]) => <Chip key={v} label={t(l)} active={category === v} onPress={() => setCategory(v)} />)}
      </View>
      <Text style={[ty.small, { fontWeight: '600' }]}>{t("Muammo")}</Text>
      <TextInput style={[input, { minHeight: 120, textAlignVertical: 'top' }]} multiline maxLength={2000} value={message} onChangeText={setMessage}
        placeholder={t("Masalan: Bildirishnomalar kelmayapti, sozlamalarda yoqilgan.")} placeholderTextColor={c.muted} />
      {askPhone && (
        <>
          <Text style={[ty.small, { fontWeight: '600' }]}>{t("Bog'lanish uchun telefon raqamingiz")}</Text>
          <TextInput style={input} keyboardType="phone-pad" maxLength={20} value={contact} onChangeText={setContact} placeholder="+998" placeholderTextColor={c.muted} />
        </>
      )}
      <Text style={ty.small}>{t("Parol yoki karta raqamini yozmang — ular avtomatik yashiriladi.")}</Text>
      <ErrorText text={error} />
      <Button title={t("Yuborish")} icon="send" busy={busy} onPress={() => { void submit(); }} />
    </View>
  );
}
