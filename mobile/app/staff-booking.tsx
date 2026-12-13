// Xodim kabineti: yangi bron (TZ 2026-12-12). "Hozir" — kelgan mijoz shu daqiqadan qabul qilinadi; "Vaqt tanlash" —
// bo'sh vaqtlardan biri. Qabulxona/direktor istalgan mutaxassisga, mutaxassis faqat o'ziga yozadi.
// Bo'sh vaqt, ish soati va huquqni server tekshiradi (sql/084, 085); bu yerda faqat bo'sh vaqtlar ko'rsatiladi.
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useHeaderHeight } from 'expo-router/react-navigation';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { api, ApiError, Slot, StaffAppointment } from '../src/api';
import { useAuth } from '../src/auth';
import { t } from '../src/i18n';
import { canBookAnyone, canBookSelf, useStaffBusiness } from '../src/staffBusiness';
import {
  backupPhone, Button, Chip, dateTimeOf, dayOf, EmptyState, ErrorText, Field, font, Icon, makeStyles, money, nextDays, Segments, timeOf, useBottomSpace,
  useTheme, useTopInset, useType,
} from '../src/ui';

type ServiceItem = { id: number; name: string; minutes: number; price: number };
type Master = { id: number; full_name: string; service_ids: number[] };
type WalkIn = {
  member_id: number; full_name: string; price: number; duration_min: number; free: boolean; busy_until: string | null; on_shift: boolean;
  busy_from?: string | null;          // kelajakda bo'lsa: hozir bo'sh, lekin xizmat shu vaqtgacha tugamaydi
  room_free?: boolean;                // kerakli xona/kreslo bormi
};
type Mode = 'now' | 'later';

const POLL_MS = 20_000;
const SEARCH_FROM = 8;                        // shuncha xizmatdan keyin ro'yxatda qidiruv chiqadi
const DAYS = 14;
const WD = [t("Ya"), t("Du"), t("Se"), t("Ch"), t("Pa"), t("Ju"), t("Sh")];
const weekday = (d: string) => WD[new Date(`${d}T00:00:00Z`).getUTCDay()];
/** Boshqa kungacha band (ta'til) — sana ham: "18:00 gacha" degan yozuv bugunni anglatadi */
const when = (iso: string) => (dayOf(iso) === dayOf(new Date().toISOString()) ? timeOf(iso) : dateTimeOf(iso));
const busyLater = (w: WalkIn) => !!w.busy_from && new Date(w.busy_from).getTime() > Date.now();
const noRoom = (w: WalkIn) => !w.busy_until && w.room_free === false;
// Matnlar web/src/modules/calendar/walkIn.ts bilan mos tutilsin
const busyLabel = (w: WalkIn) => (noRoom(w) ? t("Bo'sh xona yo'q") : !w.busy_until ? t("Band")
  : busyLater(w) ? t("{a} dan band", { a: when(w.busy_from!) }) : t("{a} gacha band", { a: when(w.busy_until) }));
const myBusyText = (w: WalkIn) => (noRoom(w) ? t("Bu xizmat uchun hozir bo'sh xona yoki kreslo yo'q") : !w.busy_until ? t("Band")
  : busyLater(w) ? t("Bu xizmatga vaqt yetmaydi: {a} dan bandsiz", { a: when(w.busy_from!) })
    : t("Siz {a} gacha bandsiz", { a: when(w.busy_until) }));
const nobodyLabel = (all: WalkIn[]) => (all.some((w) => w.free) ? t("Ish vaqtida emas") : all.some(noRoom) ? t("Bo'sh xona yo'q")
  : all.some(busyLater) ? t("Vaqt yetmaydi") : t("Hozir hamma band"));
const messageOf = (e: unknown) => (e instanceof ApiError ? e.message : t("Internetni tekshirib, qayta urinib ko'ring"));

export default function StaffBooking() {
  const router = useRouter();
  const params = useLocalSearchParams<{ day?: string }>();
  const { me } = useAuth();
  const { current } = useStaffBusiness(me);
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const bottom = useBottomSpace(12);
  const header = useHeaderHeight();              // busiz tugma klaviatura ostida qolardi

  const b = current?.business_id;
  const own = current?.member_id ?? null;
  const anyone = !!current && canBookAnyone(current);
  const allowed = anyone || (!!current && canBookSelf(current));

  const [days] = useState(() => nextDays(DAYS));
  const wanted = params.day && days.includes(params.day) ? params.day : days[0];
  const [mode, setMode] = useState<Mode>(wanted === days[0] ? 'now' : 'later');
  const [services, setServices] = useState<ServiceItem[] | null>(null);
  const [masters, setMasters] = useState<Master[]>([]);
  const [serviceId, setServiceId] = useState<number | null>(null);
  const [member, setMember] = useState<number | null>(null);         // null = istalgan (faqat qabulxona)
  const [day, setDay] = useState(wanted);
  const [walkIn, setWalkIn] = useState<WalkIn[] | null>(null);
  const [slots, setSlots] = useState<Slot[] | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [known, setKnown] = useState<string | null>(null);           // shu raqamdagi mijozning bazadagi ismi
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const service = services?.find((x) => x.id === serviceId) ?? null;
  const able = masters.filter((m) => serviceId !== null && m.service_ids.includes(serviceId));

  useEffect(() => {
    if (!b || !allowed) return;
    let live = true;
    (async () => {
      try {
        let list: ServiceItem[];
        if (anyone) {
          const o = await api<{ services: { id: number; name: string; duration_min: number; price: number }[]; staff: Master[] }>(
            `/businesses/${b}/reception/options`);
          // Hech kim bajarmaydigan xizmatga baribir yozib bo'lmaydi
          list = o.services.filter((x) => o.staff.some((m) => m.service_ids.includes(x.id)))
            .map((x) => ({ id: x.id, name: x.name, minutes: x.duration_min, price: x.price }));
          if (live) setMasters(o.staff);
        } else {
          list = (await api<{ service_id: number; name: string; duration_min: number; custom_duration: number | null; price: number }[]>(
            `/businesses/${b}/my-services`))
            .map((x) => ({ id: x.service_id, name: x.name, minutes: x.custom_duration ?? x.duration_min, price: x.price }));
        }
        if (!live) return;
        setServices(list);
        setServiceId(list[0]?.id ?? null);
      } catch (e) {
        if (live) setError(messageOf(e));
      }
    })();
    return () => { live = false; };
  }, [b, anyone, allowed]);

  // Faqat oxirgi so'rov javobi ko'rsatiladi: xizmat/sana tez almashtirilsa eski vaqtlar chiqib qolmasin
  const seq = useRef(0);
  const load = useCallback(async () => {
    if (!b || !serviceId) return;
    const my = ++seq.current;
    try {
      if (mode === 'now') {
        const rows = await api<WalkIn[]>(`/businesses/${b}/reception/walk-in?service_id=${serviceId}`);
        if (my === seq.current) setWalkIn(rows);
      } else {
        const q = `service_id=${serviceId}&date=${day}&step=15`;
        const rows = !anyone ? (await api<{ slots: Slot[] }>(`/businesses/${b}/my-slots?${q}`)).slots
          : member === null ? await api<Slot[]>(`/businesses/${b}/reception/slots?${q}`)
            : (await api<{ slots: Slot[] }>(`/businesses/${b}/slots?member_id=${member}&${q}`)).slots;
        if (my === seq.current) setSlots(rows);
      }
    } catch (e) {
      if (my === seq.current) setError(messageOf(e));
    }
  }, [b, serviceId, mode, day, member, anyone]);

  useEffect(() => {
    setWalkIn(null);
    setSlots(null);
    setSlot(null);
    setError(null);
    void load();
    if (mode !== 'now') return undefined;
    const timer = setInterval(() => { void load(); }, POLL_MS);       // kimdir bo'shasa yoki band bo'lsa
    return () => clearInterval(timer);
  }, [load, mode]);

  // Qabulxona: to'liq raqam yozilganda tanish mijozning ismi o'zi chiqadi
  const canSearch = !!current?.permissions?.includes('clients.view');
  const full = phone && backupPhone.valid(phone) ? backupPhone.full(phone) : null;
  useEffect(() => {
    setKnown(null);
    if (!b || !canSearch || !full) return undefined;
    let live = true;
    api<{ full_name: string; phone: string | null }[]>(`/businesses/${b}/clients?q=${encodeURIComponent(full)}`)
      .then((rows) => {
        const hit = rows.find((r) => r.phone === full);
        if (live && hit) {
          setKnown(hit.full_name);
          setName((x) => x.trim() || hit.full_name);
        }
      })
      .catch(() => { /* yordamchi qidiruv — bron usiz ham ishlaydi */ });
    return () => { live = false; };
  }, [b, canSearch, full]);

  const free = walkIn?.filter((w) => w.free) ?? [];
  const chosen = anyone ? free.find((w) => w.member_id === member) ?? null : walkIn?.find((w) => w.member_id === own) ?? null;
  const anyFree = free.some((w) => w.on_shift);
  const timeReady = mode === 'later' ? slot !== null
    : anyone ? (member === null ? anyFree : chosen !== null) : !!chosen?.free && chosen.on_shift;

  const send = async (outside: boolean) => {
    setBusy(true);
    setError(null);
    const body = { service_id: serviceId, member_id: anyone ? member : own, client_name: name.trim(), client_phone: full };
    try {
      const a = mode === 'now'
        ? await api<StaffAppointment>(`/businesses/${b}/reception/walk-in`, { method: 'POST', body: { ...body, outside_hours: outside } })
        : await api<StaffAppointment>(`/businesses/${b}/reception/appointments`, { method: 'POST', body: { ...body, starts_at: slot!.starts_at } });
      router.dismissTo({ pathname: '/staff', params: { day: dayOf(a.starts_at), at: String(Date.now()) } });
    } catch (e) {
      setError(messageOf(e));
      if (e instanceof ApiError && e.status === 409) {               // vaqt hozirgina band bo'ldi — ro'yxat yangilanadi
        setSlot(null);
        void load();
      }
    } finally {
      setBusy(false);
    }
  };

  const submit = () => {
    if (name.trim().length < 2) return setError(t("Mijoz ismini yozing"));
    if (phone && !full) return setError(t("Telefon raqamini to'liq yozing yoki bo'sh qoldiring"));
    if (mode === 'now' && anyone && chosen && !chosen.on_shift) {
      return Alert.alert(t("Ish vaqtidan tashqari"),
        t("Hozir {a} ish vaqtida emas yoki xizmat ish vaqti ichida tugamaydi. Baribir qabul qilinsinmi?", { a: chosen.full_name }), [
          { text: t("Yo'q"), style: 'cancel' },
          { text: t("Ha, qabul qilinsin"), onPress: () => { void send(true); } },
        ]);
    }
    return void send(false);
  };

  if (!allowed) {
    return <EmptyState icon="lock-closed-outline" title={t("Bron qo'shish yopiq")} text={t("Bu huquqni muassasa direktori beradi.")} />;
  }
  if (services?.length === 0) {
    return <EmptyState icon="briefcase-outline" title={t("Xizmat biriktirilmagan")}
      text={t("Avval direktor xizmatni mutaxassisga biriktirishi kerak.")} />;
  }

  const status = (w: WalkIn) => (!w.free ? busyLabel(w)
    : w.on_shift ? t("Bo'sh") : t("Ish vaqtida emas"));
  const tone = (w: WalkIn) => (!w.free ? c.danger : w.on_shift ? c.success : c.warning);

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: c.bg }} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      keyboardVerticalOffset={header}>
      <ScrollView style={{ flex: 1 }} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, paddingBottom: 24, gap: 14 }}>
        <Segments<Mode> value={mode} onChange={setMode}
          options={[{ id: 'now', label: t("Hozir") }, { id: 'later', label: t("Vaqt tanlash") }]} />

        {!services && !error && <ActivityIndicator color={c.accent} style={{ marginTop: 24 }} />}
        {service && (
          <Pressable onPress={() => setPicking(true)} style={s.select} accessibilityRole="button" accessibilityLabel={t("Xizmatni tanlang")}>
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={ty.small}>{t("Xizmat")}</Text>
              <Text style={ty.h3} numberOfLines={2}>{service.name}</Text>
              <Text style={ty.small}>{t("{a} daqiqa", { a: service.minutes })} · {money(service.price)}</Text>
            </View>
            <Icon name="chevron-down" size={20} color={c.muted} />
          </Pressable>
        )}

        {service && mode === 'now' && (
          <View style={{ gap: 8 }}>
            {!walkIn && !error && <ActivityIndicator color={c.accent} />}
            {walkIn && !anyone && (
              <View style={[s.select, { gap: 10 }]} accessibilityLiveRegion="polite">
                <View style={[s.dot, { backgroundColor: chosen ? tone(chosen) : c.danger }]} />
                <Text style={[ty.body, { flex: 1 }]}>
                  {!chosen ? t("Siz hozir bronga yopiqsiz. Direktorga murojaat qiling.")
                    : !chosen.free ? myBusyText(chosen)
                      : chosen.on_shift ? t("Siz bo'shsiz — bron hozir boshlanadi")
                        : t("Hozir ish vaqtingiz emas yoki xizmat ish vaqti ichida tugamaydi")}
                </Text>
              </View>
            )}
            {walkIn && anyone && (
              <>
                <MasterRow name={t("Istalgan bo'sh mutaxassis")} note={anyFree ? t("Bo'sh") : nobodyLabel(walkIn)}
                  color={anyFree ? c.success : free.length ? c.warning : c.danger} on={member === null} off={!anyFree} onPress={() => setMember(null)} />
                {walkIn.map((w) => (
                  <MasterRow key={w.member_id} name={w.full_name} note={status(w)} color={tone(w)} on={w.free && member === w.member_id}
                    off={!w.free} onPress={() => setMember(w.member_id)} />
                ))}
              </>
            )}
          </View>
        )}

        {service && mode === 'later' && (
          <View style={{ gap: 12 }}>
            {anyone && (
              <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
                <Chip label={t("Istalgan")} active={member === null} onPress={() => setMember(null)} />
                {able.map((m) => <Chip key={m.id} label={m.full_name} active={member === m.id} onPress={() => setMember(m.id)} />)}
              </View>
            )}
            <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginHorizontal: -16 }}
              contentContainerStyle={{ paddingHorizontal: 16, gap: 8 }} keyboardShouldPersistTaps="handled">
              {days.map((d, i) => {
                const on = d === day;
                return (
                  <Pressable key={d} onPress={() => setDay(d)} style={[s.day, on && s.on]} accessibilityRole="tab" accessibilityState={{ selected: on }}>
                    <Text style={{ fontSize: 11, ...font('700'), color: on ? c.ctaText : c.muted }}>{i === 0 ? t("Bugun") : weekday(d)}</Text>
                    <Text style={{ fontSize: 18, ...font('800'), color: on ? c.ctaText : c.text }}>{Number(d.slice(8))}</Text>
                  </Pressable>
                );
              })}
            </ScrollView>
            {!slots && !error && <ActivityIndicator color={c.accent} />}
            {slots?.length === 0 && <Text style={[ty.small, { textAlign: 'center', paddingVertical: 12 }]}>{t("Bu kunga bo'sh vaqt yo'q")}</Text>}
            <View style={s.grid}>
              {slots?.map((x) => {
                const on = slot?.starts_at === x.starts_at;
                return (
                  <Pressable key={x.starts_at} onPress={() => setSlot(x)} style={[s.slot, on && s.on]} accessibilityRole="button"
                    accessibilityState={{ selected: on }}>
                    <Text style={{ fontSize: 15, ...font('700'), color: on ? c.ctaText : c.text }}>{x.time}</Text>
                  </Pressable>
                );
              })}
            </View>
          </View>
        )}

        {service && (
          <View>
            <Field label={t("Mijoz ismi")} value={name} onChangeText={setName} autoCapitalize="words" maxLength={120} />
            <Field label={t("Telefon (ixtiyoriy)")} placeholder="90 123 45 67" keyboardType="phone-pad" maxLength={16}
              value={backupPhone.show(phone)} onChangeText={(x) => setPhone(backupPhone.change(x))}
              hint={known ? t("Tanish mijoz: {a}", { a: known }) : undefined} />
          </View>
        )}
      </ScrollView>
      <View style={[s.footer, { paddingBottom: bottom }]}>
        <ErrorText text={error} />
        <Button title={mode === 'now' ? t("Hozir qabul qilish") : slot ? t("{a} ga bron qilish", { a: slot.time }) : t("Vaqtni tanlang")}
          busy={busy} disabled={!service || !timeReady} onPress={submit} />
      </View>
      <ServicePicker open={picking} items={services ?? []} value={serviceId} onClose={() => setPicking(false)}
        onPick={(id) => {
          setServiceId(id);
          setMember(null);
          setPicking(false);
        }} />
    </KeyboardAvoidingView>
  );
}

function MasterRow({ name, note, color, on, off, onPress }: {
  name: string; note: string; color: string; on: boolean; off: boolean; onPress: () => void;
}) {
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  return (
    <Pressable onPress={onPress} disabled={off} style={[s.select, { gap: 10, minHeight: 52 }, on && !off && { borderColor: c.accent }, off && { opacity: 0.55 }]}
      accessibilityRole="radio" accessibilityState={{ selected: on && !off, disabled: off }}>
      <Icon name={on && !off ? 'radio-button-on' : 'radio-button-off'} size={20} color={on && !off ? c.accent : c.muted} />
      <Text style={[ty.body, { flex: 1 }]} numberOfLines={1}>{name}</Text>
      <Text style={[ty.small, { color, ...font('700') }]}>{note}</Text>
    </Pressable>
  );
}

/** Xizmatlar ro'yxati — to'liq ekranda (klinikada o'nlab xizmat bo'ladi), ko'p bo'lsa qidiruv bilan */
function ServicePicker({ open, items, value, onPick, onClose }: {
  open: boolean; items: ServiceItem[]; value: number | null; onPick: (id: number) => void; onClose: () => void;
}) {
  const { c } = useTheme();
  const s = useStyles();
  const ty = useType();
  const top = useTopInset(12);
  const { bottom } = useSafeAreaInsets();
  const [q, setQ] = useState('');
  const needle = q.trim().toLowerCase();
  return (
    <Modal visible={open} animationType="slide" onRequestClose={onClose} statusBarTranslucent navigationBarTranslucent>
      <View style={{ flex: 1, backgroundColor: c.bg, paddingTop: top, paddingHorizontal: 16 }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', marginBottom: 12 }}>
          <Text style={[ty.h2, { flex: 1 }]}>{t("Xizmatni tanlang")}</Text>
          <Pressable onPress={onClose} hitSlop={12} accessibilityRole="button" accessibilityLabel={t("Yopish")}>
            <Icon name="close" size={26} color={c.text} />
          </Pressable>
        </View>
        {items.length > SEARCH_FROM && <Field label={t("Qidirish")} value={q} onChangeText={setQ} autoCorrect={false} />}
        <FlatList data={items.filter((x) => x.name.toLowerCase().includes(needle))} keyExtractor={(x) => String(x.id)}
          keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: 8, paddingBottom: bottom + 24 }}
          renderItem={({ item }) => (
            <Pressable onPress={() => onPick(item.id)} style={[s.select, item.id === value && { borderColor: c.accent }]} accessibilityRole="button">
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={ty.h3}>{item.name}</Text>
                <Text style={ty.small}>{t("{a} daqiqa", { a: item.minutes })} · {money(item.price)}</Text>
              </View>
              {item.id === value && <Icon name="checkmark" size={20} color={c.accent} />}
            </Pressable>
          )} />
      </View>
    </Modal>
  );
}

const useStyles = makeStyles((c) => ({
  select: { flexDirection: 'row', alignItems: 'center', paddingVertical: 12, paddingHorizontal: 14, borderRadius: 18, borderWidth: 1.5,
    borderColor: c.line, backgroundColor: c.surface },
  dot: { width: 10, height: 10, borderRadius: 5 },
  day: { width: 50, paddingVertical: 10, borderRadius: 16, alignItems: 'center', gap: 2, backgroundColor: c.surface, borderWidth: 1, borderColor: c.line },
  on: { backgroundColor: c.cta, borderColor: c.cta },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  slot: { minWidth: 72, flexGrow: 1, flexBasis: '22%', minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 14, borderWidth: 1,
    borderColor: c.line, backgroundColor: c.surface },
  footer: { paddingHorizontal: 16, paddingTop: 12, borderTopWidth: 1, borderTopColor: c.line, backgroundColor: c.bg },
}));
