// Yangi yil splash'i (TZ 2026-12-15): tushuvchi qor va mavsum belgisi.
//
// Qor — BITTA Animated.Value (0→1, 12 s, cheksiz) va to'liq native driver: har bir parcha shu qiymatdan
// o'z tezligi (1–3 marta/davr), fazasi va tebranishi bilan translateY/translateX/rotate hisoblaydi. JS har kadrda
// ishlamaydi — ilova ochilayotganda JS band bo'lsa ham qor qotmaydi. Faqat transform (opacity — o'zgarmas).
// Rejim (src/motion.ts): full — 34 parcha; lite (kuchsiz qurilma) — 14; off ("Animatsiyani kamaytirish") —
// parchalar joyida turadi, harakatsiz.
//
// Bosh sahifa sarlavhasi (TZ 2026-12-16): HeaderSnow — o'sha qor faqat joylashuv + qidiruv zonasida, pastga qarab
// so'nadi (opacity ham native interpolatsiya), pointerEvents="none" — tugmalar bosilishiga ta'sir yo'q. Kam parcha
// (full 24 / lite 11 — 2026-12-16 egasi: 1,5 baravar ko'proq), off rejimda umuman chizilmaydi; ekran ko'rinmasa
// (boshqa tab) animatsiya to'xtaydi.
// SearchSnowCap — qidiruv qatori tepasida yig'ilgan qor: ~7 s davomida asta "yig'iladi" (scaleY, native driver),
// keyin turadi. SVG yo'q (yangi native modul = yangi APK), shuning uchun bir-biriga kirgan doiralar + asos chiziq;
// yorug' mavzuda oq qor oq fonda ko'rinishi uchun ostida 1 px havorang kontur qatlami.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Animated, Easing, LayoutChangeEvent, StyleSheet, View, useWindowDimensions } from 'react-native';
import { useIsFocused } from 'expo-router';

import { useMotion, type MotionMode } from './motion';
import { useTheme } from './theme';

/** Yangi yil ko'rinishi: 10-dekabrdan 14-yanvargacha (eski Yangi yil) — keyin oddiy splash o'z-o'zidan qaytadi */
export function isWinter(now = new Date()): boolean {
  const m = now.getMonth() + 1;
  const d = now.getDate();
  return (m === 12 && d >= 10) || (m === 1 && d <= 14);
}

const PERIOD = 12000;

type Flake = { x: number; size: number; speed: number; phase: number; sway: number; turns: number; spin: number;
  sprite: boolean; alpha: number };

// Har ochilishda bir xil manzara (tasodifiy, lekin barqaror) — kichik LCG
function makeFlakes(n: number): Flake[] {
  let seed = 20261231;
  const rnd = () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);
  return Array.from({ length: n }, (_, i) => {
    const near = rnd() < 0.3;                         // yaqin (katta, tiniq) va uzoq (kichik, xira) qatlam
    const sprite = near && rnd() < 0.7;
    return {
      x: (i + rnd()) / n,
      size: sprite ? 10 + rnd() * 9 : near ? 4 + rnd() * 3 : 2 + rnd() * 2.5,
      speed: near ? 2 + Math.floor(rnd() * 2) : 1 + Math.floor(rnd() * 2),
      phase: rnd(),
      sway: 6 + rnd() * 18,
      turns: 1 + rnd() * 2,
      spin: (rnd() < 0.5 ? -1 : 1) * (90 + rnd() * 180),
      sprite,
      alpha: near ? 0.85 : 0.35 + rnd() * 0.35,
    };
  });
}

/** u = (p*speed + phase) mod 1 ni native interpolatsiya nuqtalariga aylantiradi (sakrash joylari aniq qo'shiladi) */
function track(f: Flake) {
  const ps = new Set<number>();
  for (let i = 0; i <= 48; i++) ps.add(i / 48);
  for (let k = 1; k <= f.speed; k++) {
    const pj = (k - f.phase) / f.speed;
    if (pj > 0.0002 && pj < 1) { ps.add(pj - 0.0001); ps.add(pj); }
  }
  const input = [...ps].sort((a, b) => a - b);
  const u = input.map((p) => {
    const v = p * f.speed + f.phase;
    const frac = v - Math.floor(v);
    // sakrashdan oldingi nuqta: u≈1 (pastda), sakrash nuqtasi: u=0 (tepada)
    return frac;
  });
  return { input, u };
}

type SnowProps = {
  mode: MotionMode;
  /** Qor maydoni (standart — butun oyna) */
  area?: { width: number; height: number };
  /** Parchalar soni: [full/off, lite] */
  counts?: [number, number];
  /** Pastki qismda (maydonning 40% dan) asta so'nish */
  fade?: boolean;
  /** Parcha kattaligi koeffitsiyenti */
  scale?: number;
  color?: string;
  /** Rasmli parcha rangi (yorug' fonda oq ko'rinmaydi) */
  tint?: string;
  paused?: boolean;
};

export function Snowfall({ mode, area, counts = [34, 14], fade = false, scale = 1, color = '#EAF2FF', tint,
  paused = false }: SnowProps) {
  const win = useWindowDimensions();
  const { width, height } = area ?? win;
  const flakes = useMemo(() => makeFlakes(mode === 'full' || mode === 'off' ? counts[0] : counts[1]).map((f) => (
    scale === 1 ? f : { ...f, size: f.size * scale, sway: f.sway * scale })), [mode, counts[0], counts[1], scale]);
  const clock = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (mode === 'off' || paused) return;
    const anim = Animated.loop(Animated.timing(clock, {
      toValue: 1, duration: PERIOD, easing: Easing.linear, useNativeDriver: true, isInteraction: false,
    }));
    anim.start();
    return () => anim.stop();
  }, [clock, mode, paused]);

  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {flakes.map((f, i) => {
        const { input, u } = track(f);
        const span = height + f.size * 4;
        const translateY = clock.interpolate({ inputRange: input, outputRange: u.map((v) => -f.size * 2 + v * span) });
        const translateX = clock.interpolate({
          inputRange: input, outputRange: u.map((v) => f.sway * Math.sin(2 * Math.PI * v * f.turns + f.phase * 6.28)),
        });
        const transform: any[] = [{ translateX }, { translateY }];
        if (f.sprite) {
          transform.push({ rotate: clock.interpolate({ inputRange: input, outputRange: u.map((v) => `${v * f.spin}deg`) }) });
        }
        // so'nish: v (0 tepada → 1 pastda) 0.4 gacha to'liq, keyin 0 gacha kamayadi
        const opacity = fade
          ? clock.interpolate({ inputRange: input, outputRange: u.map((v) => f.alpha * (v < 0.4 ? 1 : Math.max(0, 1 - (v - 0.4) / 0.6) ** 1.5)) })
          : f.alpha;
        const style = { position: 'absolute' as const, left: f.x * width - f.size / 2, top: 0, width: f.size, height: f.size,
          opacity, transform };
        return f.sprite
          ? <Animated.Image key={i} source={require('../assets/brand/snowflake.png')} style={[style, tint ? { tintColor: tint } : null]} />
          : <Animated.View key={i} style={[style, { borderRadius: f.size, backgroundColor: color }]} />;
      })}
    </View>
  );
}

/**
 * Bosh sahifa yuqori qismi (joylashuv + qidiruv) uchun qor. Ota View ichida absolute joylashadi; o'lchamini o'zi
 * o'lchaydi. Qishdan tashqari, "Animatsiyani kamaytirish" yoqilganda yoki o'lcham hali noma'lum bo'lsa — hech narsa.
 */
export function HeaderSnow({ style }: { style?: object }) {
  const winter = useMemo(() => isWinter(), []);
  const mode = useMotion();
  const focused = useIsFocused();
  const { dark } = useTheme();
  const [area, setArea] = useState<{ width: number; height: number } | null>(null);
  if (!winter || mode === 'off') return null;
  const onLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    if (!area || Math.abs(area.width - width) > 1 || Math.abs(area.height - height) > 1) setArea({ width, height });
  };
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, { overflow: 'hidden' }, style]} onLayout={onLayout}
      accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {area && (
        <Snowfall mode={mode} area={area} counts={[24, 11]} fade scale={0.8} paused={!focused}
          color={dark ? '#EAF2FF' : '#B7C4E6'} tint={dark ? undefined : '#A8B6E2'} />
      )}
    </View>
  );
}

type Blob = { x: number; h: number; sx: number };

// Qor uyumi: ko'p, bir-biriga kirgan past ellipslar (doira + scaleX) — uchlarga qarab yupqaradi (qidiruv
// qatorining yumaloq uchlari), o'rtada notekis do'ngliklar
function makeDrift(width: number): Blob[] {
  let seed = 1231;
  const rnd = () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);
  const from = 40;
  const to = width - 40;
  const n = Math.max(8, Math.round((to - from) / 13));
  return Array.from({ length: n }, (_, i) => {
    const t = i / (n - 1);
    const edge = Math.min(1, Math.sin(Math.PI * t) * 1.8);
    return { x: from + (to - from) * t + (rnd() - 0.5) * 6, h: (3 + rnd() * 5) * (0.35 + 0.65 * edge), sx: 1.8 + rnd() * 1.4 };
  });
}

/** Qidiruv qatori ustidagi yig'ilgan qor. Ota View (qidiruv qatori o'rami) ichida absolute, eng ustda. */
export function SearchSnowCap() {
  const winter = useMemo(() => isWinter(), []);
  const mode = useMotion();
  const { dark } = useTheme();
  const [width, setWidth] = useState(0);
  const grow = useRef(new Animated.Value(0)).current;
  const drift = useMemo(() => (width ? makeDrift(width) : []), [width]);

  useEffect(() => {
    if (!winter || !width) return;
    if (mode === 'off') { grow.setValue(1); return; }
    const anim = Animated.timing(grow, {
      toValue: 1, duration: mode === 'lite' ? 4000 : 7000, delay: 600, easing: Easing.out(Easing.quad),
      useNativeDriver: true, isInteraction: false,
    });
    anim.start();
    return () => anim.stop();
  }, [grow, mode, width, winter]);

  if (!winter) return null;
  const H = 18;            // qatlam balandligi; pastki 5 px qidiruv qatori chetiga kiradi (qator marginTop 4)
  const fill = dark ? '#F2F5FB' : '#FFFFFF';
  const edge = dark ? 'rgba(255,255,255,0.22)' : '#CCD7EF';
  // pastdan o'lchov: 7 — qidiruv qatori cheti; asos 3..9 (qator chetini yopadi), do'ngliklar markazi 8 da;
  // kontur faqat tepa/yonda (pastki chiziq qator ichida ko'rinmasin)
  const shapes = (color: string, pad: number) => (
    <>
      <View style={{ position: 'absolute', left: 30 - pad, right: 30 - pad, bottom: 3, height: 6 + pad,
        borderRadius: 6, backgroundColor: color }} />
      {drift.map((b, i) => (
        <View key={i} style={{ position: 'absolute', left: b.x - b.h - pad, bottom: 8 - b.h - pad, width: (b.h + pad) * 2,
          height: (b.h + pad) * 2, borderRadius: 999, backgroundColor: color, transform: [{ scaleX: b.sx }] }} />
      ))}
    </>
  );
  return (
    <View pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
      onLayout={(e) => { const w = Math.round(e.nativeEvent.layout.width); if (Math.abs(w - width) > 1) setWidth(w); }}
      style={{ position: 'absolute', left: 0, right: 0, top: 4 + 7 - H, height: H, zIndex: 5, elevation: 5, overflow: 'hidden' }}>
      {width > 0 && (
        <Animated.View style={[StyleSheet.absoluteFill, {
          opacity: grow.interpolate({ inputRange: [0, 0.15, 1], outputRange: [0, 1, 1] }),
          transformOrigin: 'bottom', transform: [{ scaleY: grow.interpolate({ inputRange: [0, 1], outputRange: [0.15, 1] }) }],
        }]}>
          {shapes(edge, 1)}
          {shapes(fill, 0)}
        </Animated.View>
      )}
    </View>
  );
}
