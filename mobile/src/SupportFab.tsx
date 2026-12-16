// Yordam boti tugmasi (TZ 2026-12-16): barmoq bilan suriladi, qo'yilgan joyida qoladi; bosilsa — /support.
// Bosish va surish ajratilgan: bosish ichki Pressable'da (ekran o'qigichlar ham ishlaydi), 6px dan ko'p siljisa
// ota PanResponder javobni o'ziga oladi — Pressable bekor bo'ladi va onPress chaqirilmaydi.
// Chegaralar: ekran chetlari, tepada holat paneli (safe-area), pastda menyu va ochiq klaviatura.
// Joy qurilmada (secure) ulush sifatida saqlanadi — ekran o'lchami o'zgarsa ham to'g'ri qoladi.
import { MaterialCommunityIcons } from '@expo/vector-icons';
import { router } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Animated, Keyboard, PanResponder, Platform, Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { t } from './i18n';
import * as SecureStore from './secure';

const SIZE = 52;
const GAP = 12;            // chetlardan, menyu va klaviaturadan oraliq
const DRAG_SLOP = 6;       // shundan kam siljish — bosish
const KEY = 'chronix.support.fab';

type Box = { w: number; h: number };
type Pos = { x: number; y: number };

let saved: { fx: number; fy: number } | null = null;   // ilova ochiqligida tablar orasida tez tiklash

export function SupportFab({ area, bottomBar, visible }: { area: Box; bottomBar: number; visible: boolean }) {
  const { top } = useSafeAreaInsets();
  const [kb, setKb] = useState(0);
  const pos = useRef(new Animated.ValueXY({ x: -999, y: -999 })).current;
  const cur = useRef<Pos>({ x: -999, y: -999 });
  const start = useRef<Pos>({ x: 0, y: 0 });
  const [pressed, setPressed] = useState(false);
  const [dragging, setDragging] = useState(false);

  // Ruxsat etilgan to'rtburchak
  const lim = useMemo(() => {
    const floor = area.h - Math.max(bottomBar, kb) - GAP - SIZE;
    return { minX: GAP, maxX: Math.max(GAP, area.w - GAP - SIZE), minY: top + GAP, maxY: Math.max(top + GAP, floor) };
  }, [area.w, area.h, bottomBar, kb, top]);
  const limRef = useRef(lim);
  limRef.current = lim;

  const clamp = (p: Pos): Pos => {
    const l = limRef.current;
    return { x: Math.min(l.maxX, Math.max(l.minX, p.x)), y: Math.min(l.maxY, Math.max(l.minY, p.y)) };
  };
  const place = (p: Pos, animate: boolean) => {
    const c = clamp(p);
    cur.current = c;
    if (animate) Animated.spring(pos, { toValue: c, useNativeDriver: false, friction: 7, tension: 80 }).start();
    else pos.setValue(c);
  };

  // Boshlang'ich joy: saqlangan bo'lsa — o'sha, aks holda o'ng pastda (menyu ustida)
  useEffect(() => {
    if (!area.w || !area.h || !bottomBar) return;           // menyu balandligi ma'lum bo'lgach
    let alive = true;
    const apply = (s: { fx: number; fy: number } | null) => {
      if (!alive) return;
      const l = limRef.current;
      place(s ? { x: l.minX + s.fx * (l.maxX - l.minX), y: l.minY + s.fy * (l.maxY - l.minY) } : { x: l.maxX - 4, y: l.maxY }, false);
    };
    if (saved) apply(saved);
    else SecureStore.getItemAsync(KEY).then((v) => { try { saved = v ? JSON.parse(v) : null; } catch { saved = null; } apply(saved); })
      .catch(() => apply(null));
    return () => { alive = false; };
  }, [area.w, area.h, bottomBar > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  // Chegara o'zgarsa (klaviatura ochildi/yopildi, menyu balandligi) — tugma ichkariga suriladi
  useEffect(() => { if (cur.current.x > -999) place(cur.current, true); }, [lim]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const show = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow',
      // Qatlam ekran tepasidan boshlanadi (edge-to-edge): klaviatura faqat qatlam bilan ustma-ust tushgan qismi
      // hisoblanadi. Android "resize" rejimida qatlamning o'zi kichrayadi — ustma-ustlik 0 bo'ladi.
      (e) => setKb(Math.max(0, area.h - e.endCoordinates.screenY)));
    const hide = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillHide' : 'keyboardDidHide', () => setKb(0));
    return () => { show.remove(); hide.remove(); };
  }, [area.h]);

  const remember = () => {
    const l = limRef.current;
    const fx = l.maxX > l.minX ? (cur.current.x - l.minX) / (l.maxX - l.minX) : 1;
    const fy = l.maxY > l.minY ? (cur.current.y - l.minY) / (l.maxY - l.minY) : 1;
    saved = { fx, fy };
    void SecureStore.setItemAsync(KEY, JSON.stringify(saved)).catch(() => {});
  };

  const follow = (dx: number, dy: number) => {
    const c = clamp({ x: start.current.x + dx, y: start.current.y + dy });
    cur.current = c;
    pos.setValue(c);
  };

  const pan = useMemo(() => PanResponder.create({
    onStartShouldSetPanResponder: () => false,                       // bosishni Pressable oladi
    onMoveShouldSetPanResponderCapture: (_, g) => Math.abs(g.dx) > DRAG_SLOP || Math.abs(g.dy) > DRAG_SLOP,
    onMoveShouldSetPanResponder: (_, g) => Math.abs(g.dx) > DRAG_SLOP || Math.abs(g.dy) > DRAG_SLOP,
    onPanResponderTerminationRequest: () => false,
    onPanResponderGrant: () => { start.current = cur.current; setDragging(true); setPressed(false); },
    onPanResponderMove: (_, g) => follow(g.dx, g.dy),
    // Qo'yib yuborilganda joy barmoq turgan nuqtadan olinadi (JS band bo'lsa so'nggi "move" kelmay qolishi mumkin)
    onPanResponderRelease: (e, g) => { follow(e.nativeEvent.pageX - g.x0, e.nativeEvent.pageY - g.y0); setDragging(false); remember(); },
    onPanResponderTerminate: (_, g) => { follow(g.dx, g.dy); setDragging(false); remember(); },
  }), []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!visible || !area.w) return null;
  return (
    <Animated.View {...pan.panHandlers}
      style={{ position: 'absolute', left: 0, top: 0, width: SIZE, height: SIZE, transform: pos.getTranslateTransform() }}>
      <Pressable onPress={() => router.push('/support')} onPressIn={() => setPressed(true)} onPressOut={() => setPressed(false)}
        accessibilityRole="button" accessibilityLabel={t("Yordam")} accessibilityHint={t("Ikki marta bosing — yordam ochiladi. Joyini barmoq bilan surib o'zgartirish mumkin.")}
        style={{ width: SIZE, height: SIZE, borderRadius: SIZE / 2, backgroundColor: '#1f5bff', alignItems: 'center', justifyContent: 'center',
          borderWidth: 3, borderColor: 'rgba(255,255,255,0.85)', transform: [{ scale: dragging ? 1.08 : pressed ? 0.94 : 1 }],
          shadowColor: '#0a1650', shadowOpacity: dragging ? 0.45 : 0.35, shadowRadius: dragging ? 16 : 12,
          shadowOffset: { width: 0, height: dragging ? 10 : 6 }, elevation: dragging ? 12 : 8 }}>
        <MaterialCommunityIcons name="robot-happy-outline" size={26} color="#FFFFFF" />
        <View style={{ position: 'absolute', right: -1, bottom: 1, width: 12, height: 12, borderRadius: 6,
          backgroundColor: '#34d399', borderWidth: 2, borderColor: '#FFFFFF' }} />
      </Pressable>
    </Animated.View>
  );
}
