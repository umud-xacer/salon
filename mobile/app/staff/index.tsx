// Xodim kabineti: kunlik bronlar. Mutaxassis faqat o'z mijozlarini ko'radi (server RLS), direktor/admin/qabulxona — butun
// muassasani. Amallar: tasdiqlash, "Mijoz keldi", boshlash, yakunlash, "Kelmadi", mijozga qo'ng'iroq.
// Kim nima qila olishini server hal qiladi (guard_appointments, app.mark_arrived) — rad etilsa xabari ko'rsatiladi.
// Yakunlangan bron: "To'lov qabul qilindi" (TZ 2026-12-11) — tasdiqlangandan keyingina hisobot va oylikka tushadi.
import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActionSheetIOS, Alert, AppState, FlatList, Linking, Platform, Pressable, RefreshControl, ScrollView, ScrollViewInstance, Text, View } from 'react-native';

import { StaffAlertsBanner } from '../../src/StaffAlerts';
import { api, ApiError, StaffAppointment } from '../../src/api';
import { useAuth } from '../../src/auth';
import { onStaffBookingChange } from '../../src/staffNotices';
import { getLang, pickList, t } from '../../src/i18n';
import { canBookAnyone, canBookSelf, membershipTitle, ROLE_NAMES, seesAll, useStaffBusiness } from '../../src/staffBusiness';
import {
  Badge, Button, dayOf, EmptyState, FadeIn, Icon, makeStyles, money, timeOf, useTabSpace, useTheme, useTopInset, useType,
} from '../../src/ui';
import { useConnection, useOnReconnect } from '../../src/connection';
import { LIST_PERF } from '../../src/motion';

type Tone = 'accent' | 'success' | 'warning' | 'danger';
type Next = 'confirmed' | 'in_progress' | 'completed' | 'no_show';

const STATUS: Record<StaffAppointment['status'], { label: string; tone: Tone }> = {
  pending: { label: t("Tasdiq kutilmoqda"), tone: 'warning' },
  confirmed: { label: t("Tasdiqlangan"), tone: 'accent' },
  in_progress: { label: t("Jarayonda"), tone: 'accent' },
  completed: { label: t("Yakunlangan"), tone: 'success' },
  cancelled: { label: t("Bekor qilingan"), tone: 'danger' },
  no_show: { label: t("Kelinmadi"), tone: 'danger' },
};

const WEEK_UZ = ['Ya', 'Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh'];
const WEEK_RU = ['Вс', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'];
const POLL_MS = 60_000;

const today = () => dayOf(new Date().toISOString());
const addDays = (day: string, n: number) => {
  const [y, m, d] = day.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
};
const weekday = (day: string) => {
  const [y, m, d] = day.split('-').map(Number);
  return (getLang() === 'ru' ? WEEK_RU : WEEK_UZ)[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
};

export default function StaffToday() {
  const { me } = useAuth();
  const { list, current, select } = useStaffBusiness(me);
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const top = useTopInset(12);
  const tabSpace = useTabSpace();
  const [day, setDay] = useState(today);
  const [items, setItems] = useState<StaffAppointment[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const { offline } = useConnection();
  const [marks, setMarks] = useState<Record<string, number>>({});   // sana -> faol bronlar soni (nuqta uchun)
  const strip = useRef<ScrollViewInstance>(null);

  const router = useRouter();
  const booked = useLocalSearchParams<{ day?: string; at?: string }>();
  // Yangi bron qo'shilgach — o'sha kun ochiladi
  useEffect(() => { if (booked.day) setDay(booked.day); }, [booked.day, booked.at]);

  const businessId = current?.business_id;
  const days = useMemo(() => Array.from({ length: 17 }, (_, i) => addDays(today(), i - 3)), []);

  // Sana qatori ostidagi nuqtalar: qaysi kunda faol bron bor (xodimga — faqat o'ziniki, RLS)
  const loadMarks = useCallback(async () => {
    if (!businessId) return;
    try {
      const rows = await api<{ day: string; count: number }[]>(
        `/businesses/${businessId}/appointments/days?start=${days[0]}&days=${days.length}`);
      setMarks(Object.fromEntries(rows.map((r) => [r.day, r.count])));
    } catch { /* belgi ixtiyoriy — jadval baribir ishlaydi */ }
  }, [businessId, days]);

  const load = useCallback(async (quiet = false) => {
    if (!businessId) return;
    void loadMarks();
    if (!quiet) setLoading(true);
    try {
      setItems(await api<StaffAppointment[]>(`/businesses/${businessId}/appointments?date=${day}`));
      setError(null);
    } catch (e) {
      // Internet yo'q — pastdagi panel aytadi, eski ro'yxat ko'rinib turadi (qizil matn shart emas)
      setError(e instanceof ApiError && e.code === 'network' ? null : e instanceof ApiError ? e.message : t("Yuklab bo'lmadi"));
    } finally {
      setLoading(false);
    }
  }, [businessId, day, loadMarks]);

  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useOnReconnect(() => { void load(true); });      // internet qaytdi — bronlar darhol yangilanadi

  // Yangi bronlar va mijoz javoblari — ilova ochiq turganda har daqiqada
  useEffect(() => {
    const timer = setInterval(() => { if (AppState.currentState === 'active') void load(true); }, POLL_MS);
    const sub = AppState.addEventListener('change', (st) => { if (st === 'active') void load(true); });
    const off = onStaffBookingChange(() => { void load(true); });      // yangi bron xabari keldi — daqiqani kutmaydi
    return () => {
      clearInterval(timer);
      sub.remove();
      off();
    };
  }, [load]);

  const act = async (a: StaffAppointment, run: () => Promise<StaffAppointment>) => {
    setBusyId(a.id);
    try {
      const updated = await run();
      setItems((xs) => xs.map((x) => (x.id === a.id ? { ...x, ...updated } : x)));
      void loadMarks();
    } catch (e) {
      Alert.alert(t("Bajarib bo'lmadi"), e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
    } finally {
      setBusyId(null);
    }
  };

  const setStatus = (a: StaffAppointment, status: Next) => act(a, () =>
    api<StaffAppointment>(`/businesses/${businessId}/appointments/${a.id}/status`, { method: 'PATCH', body: { status } }));

  const arrived = (a: StaffAppointment) => act(a, () =>
    api<StaffAppointment>(`/businesses/${businessId}/appointments/${a.id}/arrived`, { method: 'POST', body: { arrived: !a.arrived_at } }));

  const noShow = (a: StaffAppointment) => Alert.alert(t("Mijoz kelmadimi?"), t("Bron «Kelinmadi» deb belgilanadi va hisobotda «Kelmagan»ga yoziladi."), [
    { text: t("Yo'q"), style: 'cancel' },
    { text: t("Ha, kelmadi"), style: 'destructive', onPress: () => { void setStatus(a, 'no_show'); } },
  ]);

  // "Bekor qilish": tasodifiy bosilmasin — avval qayta so'raladi. Usta o'z bronini, qabulxona/direktor istalganini
  // bekor qiladi (server: app.cancel_appointment, sql/094). Mijozga "Bron bekor qilindi" xabari server orqali ketadi.
  const cancel = (a: StaffAppointment) => Alert.alert(t("Aniq bekor qilasizmi?"),
    t("{a}, {b} bron «Bekor qilingan» bo'ladi va mijozga xabar boradi.", { a: a.client_name || t("Mijoz"), b: timeOf(a.starts_at) }), [
      { text: t("Bekor qilmaslik"), style: 'cancel' },
      { text: t("Ha, bekor qilish"), style: 'destructive', onPress: () => {
        void act(a, async () => {
          try {
            return await api<StaffAppointment>(`/appointments/${a.id}/cancel`, { method: 'POST', body: { reason: null } });
          } catch (e) {
            if (e instanceof ApiError && e.status === 404) throw new ApiError(404, e.code, t("Bu bronni bekor qilishga ruxsatingiz yo'q"));
            throw e;
          }
        });
      } },
    ]);

  const call = async (a: StaffAppointment) => {
    try {
      const url = a.client_phone
        ? `tel:${a.client_phone.replace(/[^+\d]/g, '')}`
        : (await api<{ tel_url: string }>(`/appointments/${a.id}/client-contact`)).tel_url;
      await Linking.openURL(url);
    } catch (e) {
      Alert.alert(t("Qo'ng'iroq qilib bo'lmadi"), e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
    }
  };

  const pickBusiness = () => {
    if (list.length < 2) return;
    const names = list.map(membershipTitle);
    if (Platform.OS === 'ios') {
      ActionSheetIOS.showActionSheetWithOptions({ options: [...names, t("Bekor qilish")], cancelButtonIndex: names.length },
        (i) => { if (i < list.length) select(list[i].business_id); });
    } else {
      Alert.alert(t("Muassasani tanlang"), undefined, [
        ...list.map((m) => ({ text: membershipTitle(m), onPress: () => select(m.business_id) })),
        { text: t("Bekor qilish"), style: 'cancel' as const },
      ]);
    }
  };

  // To'lov olish: kassir/qabulxona — istalgan bron; qabulxonasiz muassasada usta — o'z mijozidan (server tekshiradi)
  const canAccept = !!current?.permissions?.some((p) => p === 'payments.accept' || p === 'payments.accept_own');
  // Bekor qilish — server qoidasi bilan bir xil (sql/094): qabulxona/direktor istalganini, xodim o'z bronini
  const canCancel = (a: StaffAppointment) => !!current?.permissions?.includes('appointments.manage')
    || (!!current?.permissions?.includes('appointments.manage_own') && a.member_id === current?.member_id);
  const active = items.filter((a) => a.status !== 'cancelled');
  const done = active.filter((a) => a.status === 'completed').length;
  // Tushum — hisobotdagi qoida bilan bir xil: faqat to'lovi tasdiqlangan bronlar; qolgani "kutilmoqda" bo'lib turadi
  const sumOf = (list: StaffAppointment[]) => list.reduce((sum, a) => sum + a.total_price - (a.discount ?? 0), 0);
  const received = sumOf(active.filter((a) => a.payment_confirmed_at));
  const waiting = sumOf(active.filter((a) => !a.payment_confirmed_at && a.status !== 'no_show'));
  const isToday = day === today();
  const future = day > today();
  const canBook = !!current && (canBookAnyone(current) || canBookSelf(current));
  const showMaster = current ? seesAll(current) : false;
  const firstName = me?.user.full_name?.trim().split(/\s+/)[0] ?? '';

  if (!current) {
    return (
      <View style={{ flex: 1, backgroundColor: c.bg, paddingTop: top }}>
        <EmptyState icon="briefcase-outline" title={t("Muassasa topilmadi")}
          text={t("Hisobingiz hech bir muassasaga biriktirilmagan. Rahbaringizga murojaat qiling.")} />
      </View>
    );
  }

  // Tasdiqlanmagan ariza: server bo'limlarni yopiq tutadi (sql/083). Boshqa muassasasi ham bo'lsa — almashtira olsin
  if (current.business_status === 'pending' && list.length === 1) {
    return (
      <View style={{ flex: 1, backgroundColor: c.bg, paddingTop: top }}>
        <EmptyState icon="hourglass-outline" title={t("Arizangiz ko'rib chiqilmoqda")}
          text={t("Chronix jamoasi tasdiqlagach, muassasangiz shu yerda ochiladi. Xabar Telegram orqali keladi.")} />
      </View>
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <FlatList
        {...LIST_PERF}
        data={items}
        keyExtractor={(a) => String(a.id)}
        contentContainerStyle={{ paddingTop: top, paddingBottom: tabSpace, paddingHorizontal: 16 }}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={() => { void load(); }} />}
        ListHeaderComponent={(
          <View>
            <Text style={ty.small}>{firstName ? t("Salom, {a}!", { a: firstName }) : t("Salom!")}</Text>
            <Pressable onPress={pickBusiness} disabled={list.length < 2} style={s.business} accessibilityRole="button"
              accessibilityLabel={t("Muassasani tanlang")}>
              <Text style={[ty.h1, { flexShrink: 1 }]} numberOfLines={1}>{membershipTitle(current)}</Text>
              {list.length > 1 && <Icon name="chevron-down" size={20} color={c.text} />}
            </Pressable>
            <Text style={[ty.small, { marginTop: 2 }]}>
              {current.title || ROLE_NAMES[current.role] || current.role}
            </Text>

            <ScrollView ref={strip} horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 18, marginHorizontal: -16 }}
              contentContainerStyle={{ paddingHorizontal: 16, gap: 8 }}
              onLayout={() => strip.current?.scrollTo({ x: 3 * 58 - 16, animated: false })}>
              {days.map((d) => {
                const on = d === day;
                const n = marks[d] ?? 0;
                return (
                  <Pressable key={d} onPress={() => setDay(d)} style={[s.day, on && s.dayOn]} accessibilityRole="tab"
                    accessibilityState={{ selected: on }}
                    accessibilityHint={n ? t("{n} ta bron", { n }) : t("Bron yo'q")}>
                    <Text style={[s.dayWeek, on && { color: c.ctaText }]}>{d === today() ? t("Bugun") : weekday(d)}</Text>
                    <Text style={[s.dayNum, on && { color: c.ctaText }]}>{Number(d.slice(8))}</Text>
                    <View style={[s.dot, n > 0 && { backgroundColor: on ? c.ctaText : c.accent }]} />
                  </Pressable>
                );
              })}
            </ScrollView>

            <View style={s.stats}>
              <Stat value={String(active.length)} label={t("Bronlar")} />
              <Stat value={String(done)} label={t("Yakunlandi")} />
              <Stat value={money(future ? waiting : received)} label={future ? t("Kutilayotgan tushum") : t("Kunlik tushum")}
                note={!future && waiting > 0 ? t("+{a} kutilmoqda", { a: money(waiting) }) : undefined} />
            </View>
            {canBook && (
              <View style={{ marginTop: 14 }}>
                <Button title={t("Yangi bron")} icon="add" onPress={() => router.push({ pathname: '/staff-booking', params: { day } })} />
              </View>
            )}
            <StaffAlertsBanner />
            {error && <Text style={{ color: c.danger, marginTop: 12 }}>{error}</Text>}
            <Text style={[ty.h2, { marginTop: 22, marginBottom: 10 }]}>{isToday ? t("Bugungi bronlar") : t("Bronlar")}</Text>
          </View>
        )}
        ListEmptyComponent={loading ? undefined : offline ? (
          <EmptyState icon="cloud-offline-outline" title={t("Bronlar yuklanmadi")}
            text={t("Internet qaytishi bilan bu kunning bronlari shu yerda ko'rinadi")} />
        ) : (
          <EmptyState icon="calendar-clear-outline" title={t("Bu kunga bron yo'q")}
            text={t("Hozircha mijozlar yo'q. Yangi bron tushsa, shu yerda ko'rinadi va bildirishnoma keladi")} />
        )}
        renderItem={({ item: a, index }) => {
          const st = STATUS[a.status];
          const open = a.status === 'pending' || a.status === 'confirmed' || a.status === 'in_progress';
          const busy = busyId === a.id;
          const services = pickList(a.services, a.services_ru).join(', ');
          return (
            <FadeIn delay={Math.min(index, 6) * 40}>
              <View style={[s.card, a.status === 'cancelled' && { opacity: 0.55 }]}>
                <View style={{ flexDirection: 'row', gap: 14 }}>
                  <View style={s.time}>
                    <Text style={s.timeStart}>{timeOf(a.starts_at)}</Text>
                    <Text style={ty.small}>{timeOf(a.ends_at)}</Text>
                  </View>
                  <View style={{ flex: 1, gap: 4 }}>
                    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                      <Text style={[ty.h3, { flex: 1 }]} numberOfLines={1}>{a.client_name || t("Mijoz")}</Text>
                      <Badge label={st.label} tone={st.tone} />
                    </View>
                    <Text style={ty.small} numberOfLines={2}>{services}</Text>
                    {showMaster && a.member_name && (
                      <Text style={ty.small} numberOfLines={1}>
                        <Icon name="person-outline" size={12} color={c.muted} /> {a.member_name}
                        {a.resource_name ? ` · ${a.resource_name}` : ''}
                      </Text>
                    )}
                    <Text style={[ty.small, { color: c.text, fontWeight: '700' }]}>{money(a.total_price - (a.discount ?? 0))}</Text>
                  </View>
                </View>

                {(a.client_alert || a.client_allergies || (a.client_medical?.length ?? 0) > 0) && (
                  <View style={s.alert}>
                    <Icon name="warning-outline" size={16} color={c.danger} />
                    <Text style={[ty.small, { flex: 1, color: c.text }]}>
                      {[a.client_alert, a.client_allergies && t("Allergiya: {a}", { a: a.client_allergies }), ...(a.client_medical ?? [])]
                        .filter(Boolean).join(' · ')}
                    </Text>
                  </View>
                )}
                {a.client_note ? <Text style={[ty.small, { fontStyle: 'italic' }]}>«{a.client_note}»</Text> : null}
                {a.attendance === 'confirmed' && open && (
                  <Text style={[ty.small, { color: c.success }]}>{t("Mijoz kelishini tasdiqladi")}</Text>
                )}
                {a.attendance === 'no_response' && open && (
                  <Text style={[ty.small, { color: c.danger }]}>{t("Mijoz eslatmaga javob bermadi — qo'ng'iroq qiling")}</Text>
                )}
                {a.arrived_at && open && (
                  <Text style={[ty.small, { color: c.success }]}>{t("Mijoz keldi: {a}", { a: timeOf(a.arrived_at) })}</Text>
                )}

                {/* Tasdiq kutilayotgan bron: Tasdiqlash / Telefon qilish / Bekor qilish. Vaqti o'tgan bronni bekor qilib
                    bo'lmaydi (server) — u yerda "Kelmadi" qoladi */}
                {a.status === 'pending' && (
                  <View style={{ gap: 8 }}>
                    <Button title={t("Tasdiqlash")} icon="checkmark-circle-outline" compact busy={busy}
                      onPress={() => { void setStatus(a, 'confirmed'); }} />
                    <View style={s.actions}>
                      {/* Raqam: qabulxonaga darhol; ustaga — o'z kutayotgan broni bo'yicha serverdan, auditga yoziladi (094) */}
                      {(a.client_phone || a.needs_contact || canCancel(a)) && (
                        <View style={{ flex: 1 }}>
                          <Button title={t("Telefon qilish")} icon="call-outline" kind="soft" compact disabled={busy} onPress={() => { void call(a); }} />
                        </View>
                      )}
                      {new Date(a.starts_at).getTime() > Date.now() ? canCancel(a) && (
                        <View style={{ flex: 1 }}>
                          <Button title={t("Bekor qilish")} icon="close-circle-outline" kind="danger" compact disabled={busy} onPress={() => cancel(a)} />
                        </View>
                      ) : !a.arrived_at && (
                        <View style={{ flex: 1 }}>
                          <Button title={t("Kelmadi")} icon="close-circle-outline" kind="danger" compact disabled={busy} onPress={() => noShow(a)} />
                        </View>
                      )}
                    </View>
                  </View>
                )}
                {open && a.status !== 'pending' && (
                  <View style={s.actions}>
                    {a.status === 'confirmed' && (
                      <View style={{ flex: 1 }}>
                        <Button title={a.arrived_at ? t("Boshlash") : t("Mijoz keldi")} compact busy={busy}
                          onPress={() => { void (a.arrived_at ? setStatus(a, 'in_progress') : arrived(a)); }} />
                      </View>
                    )}
                    {/* "Kelmadi": faqat bron boshlangach va "Mijoz keldi" belgisi yo'q bo'lsa (server ham tekshiradi) */}
                    {a.status === 'confirmed' && !a.arrived_at && new Date(a.starts_at).getTime() <= Date.now() && (
                      <IconAction icon="close-circle-outline" label={t("Kelmadi")} onPress={() => noShow(a)} />
                    )}
                    {a.status === 'in_progress' && (
                      <View style={{ flex: 1 }}><Button title={t("Yakunlash")} compact busy={busy} onPress={() => { void setStatus(a, 'completed'); }} /></View>
                    )}
                    {(a.client_phone || a.needs_contact) && (
                      <IconAction icon="call-outline" label={t("Qo'ng'iroq")} onPress={() => { void call(a); }} />
                    )}
                  </View>
                )}
                {a.status === 'completed' && (
                  <PaymentConfirm businessId={businessId!} appointment={a} canAccept={canAccept}
                    onConfirmed={(at) => setItems((xs) => xs.map((x) => (x.id === a.id ? { ...x, payment_confirmed_at: at } : x)))} />
                )}
              </View>
            </FadeIn>
          );
        }}
      />
    </View>
  );
}

type PayInfo = { due: number; payment_confirmed_at?: string | null };
const METHODS: { code: string; label: string }[] = [
  { code: 'cash', label: t("Naqd") }, { code: 'card', label: t("Karta") },
  { code: 'click', label: 'Click' }, { code: 'payme', label: 'Payme' },
];

/** Yakunlangan bron kartasidagi "To'lov qabul qilindi": usul tanlanadi va tasdiq so'raladi. Takroriy bosishda
 *  server yangi to'lov yozmaydi (app.confirm_payment), tugma esa so'rov davomida o'chiq. */
function PaymentConfirm({ businessId, appointment: a, canAccept, onConfirmed }: {
  businessId: number;
  appointment: StaffAppointment;
  canAccept: boolean;
  onConfirmed: (at: string | null) => void;
}) {
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const [info, setInfo] = useState<PayInfo | null>(null);
  const [method, setMethod] = useState('cash');
  const [busy, setBusy] = useState(false);
  const base = `/businesses/${businessId}/appointments/${a.id}`;

  if (a.payment_confirmed_at) {
    return (
      <Text style={[ty.small, { color: c.success, fontWeight: '700' }]}>
        {t("To'lov qabul qilindi ✓ {a}", { a: timeOf(a.payment_confirmed_at) })}
      </Text>
    );
  }
  if (!canAccept) {
    return <Text style={[ty.small, { color: c.warning }]}>{t("To'lov hali tasdiqlanmagan — qabulxona tasdiqlaydi")}</Text>;
  }

  const start = async () => {
    setBusy(true);
    try {
      const p = await api<PayInfo>(`${base}/payments`);
      if (p.payment_confirmed_at) onConfirmed(p.payment_confirmed_at);
      else setInfo(p);
    } catch (e) {
      Alert.alert(t("Bajarib bo'lmadi"), e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    setBusy(true);
    try {
      const p = await api<PayInfo>(`${base}/payment-received`, { method: 'POST', body: { method } });
      setInfo(null);
      onConfirmed(p.payment_confirmed_at ?? new Date().toISOString());
    } catch (e) {
      Alert.alert(t("Bajarib bo'lmadi"), e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));
    } finally {
      setBusy(false);
    }
  };

  const ask = () => {
    if (!info) return;
    const label = METHODS.find((m) => m.code === method)?.label ?? method;
    Alert.alert(t("To'lov qabul qilindimi?"),
      info.due > 0 ? t("{a} · {b}. Summa kassa, hisobot va oylikka yoziladi.", { a: money(info.due), b: label })
        : t("To'lov oldindan olingan. Bron hisobot va oylikka yoziladi."),
      [{ text: t("Yo'q"), style: 'cancel' }, { text: t("Ha, qabul qilindi"), onPress: () => { void send(); } }]);
  };

  if (!info) {
    return <Button title={t("To'lov qabul qilindi")} compact busy={busy} icon="cash-outline" onPress={() => { void start(); }} />;
  }
  return (
    <View style={s.pay}>
      <Text style={[ty.small, { color: c.text }]}>
        {info.due > 0 ? t("Mijozdan olinadi: {a}", { a: money(info.due) }) : t("To'lov oldindan olingan")}
      </Text>
      {info.due > 0 && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {METHODS.map((m) => (
            <Pressable key={m.code} onPress={() => setMethod(m.code)} disabled={busy} accessibilityRole="radio"
              accessibilityState={{ selected: method === m.code }}
              style={[s.chip, method === m.code && { backgroundColor: c.cta, borderColor: c.cta }]}>
              <Text style={[ty.small, { color: method === m.code ? c.ctaText : c.text, fontWeight: '700' }]}>{m.label}</Text>
            </Pressable>
          ))}
        </View>
      )}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <View style={{ flex: 1 }}><Button title={t("Tasdiqlash")} compact busy={busy} onPress={ask} /></View>
        <View style={{ flex: 1 }}><Button title={t("Orqaga")} compact kind="outline" disabled={busy} onPress={() => setInfo(null)} /></View>
      </View>
    </View>
  );
}

function Stat({ value, label, note }: { value: string; label: string; note?: string }) {
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  return (
    <View style={s.stat}>
      <Text style={s.statValue} numberOfLines={1} adjustsFontSizeToFit>{value}</Text>
      <Text style={[ty.small, { fontSize: 12 }]} numberOfLines={1}>{label}</Text>
      {note && <Text style={[ty.small, { fontSize: 11, color: c.warning, textAlign: 'center' }]} numberOfLines={2}>{note}</Text>}
    </View>
  );
}

function IconAction({ icon, label, onPress }: { icon: 'call-outline' | 'close-circle-outline'; label: string; onPress: () => void }) {
  const { c } = useTheme();
  const s = useStyles();
  return (
    <Pressable onPress={onPress} style={s.iconAction} accessibilityRole="button" accessibilityLabel={label} hitSlop={4}>
      <Icon name={icon} size={22} color={icon === 'call-outline' ? c.accent : c.danger} />
    </Pressable>
  );
}

const useStyles = makeStyles((c) => ({
  business: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 2 },
  day: { width: 50, paddingVertical: 10, borderRadius: 16, alignItems: 'center', gap: 2, backgroundColor: c.surface,
    borderWidth: 1, borderColor: c.line },
  dayOn: { backgroundColor: c.cta, borderColor: c.cta },
  dot: { width: 5, height: 5, borderRadius: 3, marginTop: 1, backgroundColor: 'transparent' },
  dayWeek: { fontSize: 11, fontWeight: '700', color: c.muted },
  dayNum: { fontSize: 18, fontWeight: '800', color: c.text },
  stats: { flexDirection: 'row', gap: 8, marginTop: 16 },
  stat: { flex: 1, paddingVertical: 12, paddingHorizontal: 8, borderRadius: 18, backgroundColor: c.surface, borderWidth: 1,
    borderColor: c.line, alignItems: 'center', gap: 2 },
  statValue: { fontSize: 18, fontWeight: '800', color: c.text },
  pay: { gap: 10, padding: 12, borderRadius: 16, backgroundColor: c.surface2 },
  chip: { paddingVertical: 7, paddingHorizontal: 14, borderRadius: 999, borderWidth: 1, borderColor: c.line, backgroundColor: c.surface },
  card: { padding: 16, borderRadius: 22, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line, marginBottom: 12, gap: 10 },
  time: { width: 56, alignItems: 'center', paddingVertical: 6, borderRadius: 14, backgroundColor: c.surface2 },
  timeStart: { fontSize: 17, fontWeight: '800', color: c.text },
  alert: { flexDirection: 'row', gap: 8, padding: 10, borderRadius: 12, backgroundColor: c.accentSoft },
  actions: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  iconAction: { width: 44, height: 44, borderRadius: 22, borderWidth: 1.5, borderColor: c.line, alignItems: 'center', justifyContent: 'center' },
}));
