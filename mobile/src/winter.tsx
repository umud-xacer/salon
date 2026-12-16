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
import { LinearGradient } from 'expo-linear-gradient';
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

type Hill = { x: number; r: number; sx: number };

const lcg = (seed: number) => () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);

// Qor uyumi tepaliklari (qatlamli, CodePen'dagi SVG qor uyumlari kabi): har xil balandlik/kenglik, uchlarga qarab
// pasayadi (qidiruv qatorining yumaloq uchlari). back — orqa, balandroq va kamroq; front — oldingi, ko'p va past.
function makeHills(width: number, seed: number, step: number, minR: number, maxR: number): Hill[] {
  const rnd = lcg(seed);
  const from = 30;
  const to = width - 30;
  const n = Math.max(6, Math.round((to - from) / step));
  return Array.from({ length: n }, (_, i) => {
    const t = i / (n - 1);
    const edge = Math.min(1, Math.sin(Math.PI * t) * 1.7);
    return { x: from + (to - from) * t + (rnd() - 0.5) * step * 0.5, r: (minR + rnd() * (maxR - minR)) * (0.35 + 0.65 * edge),
      sx: 1.15 + rnd() * 0.6 };
  }).filter((h) => h.r >= 3);              // uchlardagi mayda, ajralib qolgan nuqtalar ko'rinmasin
}

type Drip = { x: number; w: number; h: number };
function makeDrips(width: number): Drip[] {
  const rnd = lcg(77);
  const xs = [0.2, 0.37, 0.58, 0.71, 0.86];
  return xs.map((p) => ({ x: 34 + (width - 68) * (p + (rnd() - 0.5) * 0.04), w: 2.5 + rnd() * 1.5, h: 2.5 + rnd() * 3.5 }));
}

/**
 * Qidiruv qatori ustidagi qor uyumi (TZ 2026-12-16, 2-dizayn). Qatlamlar:
 *   1) orqa tepaliklar — uzluksiz havorang qator (hajm/chuqurlik, oq tepaliklar shu fonda ko'rinadi), 2) —,
 *   3) oldingi tepaliklar — gradient (tepasi oq, pasti havorang) — hajm hissi, 4) asos + qatorga tushgan yumshoq soya,
 *   5) osilib turgan tomchi-muzchalar, 6) bir nechta yiltillagan uchqun (faqat full rejim, opacity native).
 * Ochilganda ~7 s pastdan "yig'iladi" (scaleY, native). off ("Animatsiyani kamaytirish") — tayyor, harakatsiz.
 */
export function SearchSnowCap() {
  const winter = useMemo(() => isWinter(), []);
  const mode = useMotion();
  const { dark } = useTheme();
  const [width, setWidth] = useState(0);
  const grow = useRef(new Animated.Value(0)).current;
  const twinkle = useRef(new Animated.Value(0)).current;
  const back = useMemo(() => (width ? makeHills(width, 4242, 16, 7, 13) : []), [width]);
  const front = useMemo(() => (width ? makeHills(width, 1231, 10, 3.5, 9) : []), [width]);
  const drips = useMemo(() => (width ? makeDrips(width) : []), [width]);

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

  useEffect(() => {
    if (!winter || mode !== 'full') return;
    const anim = Animated.loop(Animated.timing(twinkle, {
      toValue: 1, duration: 3200, easing: Easing.linear, useNativeDriver: true, isInteraction: false,
    }));
    anim.start();
    return () => anim.stop();
  }, [mode, twinkle, winter]);

  if (!winter) return null;
  // pastdan o'lchov (dp): 9 — qidiruv qatori cheti (qator marginTop 4, H=30 -> top = 4 + 9 - 30)
  const H = 30;
  const EDGE = 9;
  const col = dark
    ? { back: '#9FAECB', line: 'rgba(255,255,255,0.18)', top: '#FFFFFF', bottom: '#D9E2F1', shadow: 'rgba(0,0,0,0.30)', drip: '#D9E2F1' }
    : { back: '#D3DEF3', line: '#C3D0EA', top: '#FFFFFF', bottom: '#E6EDF8', shadow: 'rgba(92,112,170,0.10)', drip: '#E6EDF8' };

  const hill = (h: Hill, i: number, base: number, color: string | null, pad = 0) => {
    const d = (h.r + pad) * 2;
    const style = { position: 'absolute' as const, left: h.x - h.r - pad, bottom: base - h.r - pad, width: d, height: d,
      borderRadius: d, overflow: 'hidden' as const, transform: [{ scaleX: h.sx }] };
    return color
      ? <View key={i} style={[style, { backgroundColor: color }]} />
      : <LinearGradient key={i} colors={[col.top, col.bottom]} start={{ x: 0.5, y: 0 }} end={{ x: 0.5, y: 0.75 }} style={style} />;
  };
  const sparkles = [0.24, 0.52, 0.8];

  return (
    <View pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
      onLayout={(e) => { const w = Math.round(e.nativeEvent.layout.width); if (Math.abs(w - width) > 1) setWidth(w); }}
      style={{ position: 'absolute', left: 0, right: 0, top: 4 + EDGE - H, height: H + 12, zIndex: 5, elevation: 5, overflow: 'hidden' }}>
      {width > 0 && (
        <Animated.View style={[StyleSheet.absoluteFill, {
          opacity: grow.interpolate({ inputRange: [0, 0.15, 1], outputRange: [0, 1, 1] }),
          transformOrigin: 'bottom', transform: [{ scaleY: grow.interpolate({ inputRange: [0, 1], outputRange: [0.15, 1] }) }],
        }]}>
          {/* koordinatalar pastdan: konteyner balandligi H+12, qator cheti 12+EDGE da */}
          {/* 4) qatorga tushgan yumshoq soya (qator ichida, asos ostida) */}
          <LinearGradient colors={[col.shadow, 'transparent']} style={{ position: 'absolute', left: 34, right: 34,
            bottom: 12 + EDGE - 8, height: 5, borderRadius: 4 }} />
          {/* 1) orqa tepaliklar */}
          {back.map((h, i) => hill(h, i, 12 + EDGE + 5, col.back))}
          {/* 2) kontur yo'q: oldingi oq tepaliklar uzluksiz havorang orqa qatlam fonida ko'rinadi */}
          {/* 3) oldingi tepaliklar (gradient) + asos */}
          <LinearGradient colors={[col.top, col.bottom]} style={{ position: 'absolute', left: 52, right: 52,
            bottom: 12 + EDGE - 3, height: 6, borderRadius: 6 }} />
          {front.map((h, i) => hill(h, 200 + i, 12 + EDGE + 2, null))}
          {/* 5) muzchalar — faqat tungi mavzuda (oq fonda kulrang tayoqchadek ko'rinardi) */}
          {dark && drips.map((d, i) => (
            <View key={300 + i} style={{ position: 'absolute', left: d.x - d.w / 2, bottom: 12 + EDGE - 2 - d.h, width: d.w,
              height: d.h + 2, borderBottomLeftRadius: d.w, borderBottomRightRadius: d.w, backgroundColor: col.drip }} />
          ))}
          {/* 6) uchqunlar */}
          {mode === 'full' && sparkles.map((p, i) => (
            <Animated.View key={400 + i} style={{ position: 'absolute', left: 30 + (width - 60) * p, bottom: 12 + EDGE + 9 + i * 2,
              width: 3, height: 3, borderRadius: 2, backgroundColor: dark ? '#FFFFFF' : '#9DB2E6',
              opacity: twinkle.interpolate({ inputRange: [0, (i + 0.5) / 3 - 0.12, (i + 0.5) / 3, (i + 0.5) / 3 + 0.12, 1],
                outputRange: [0, 0, 1, 0, 0] }) }} />
          ))}
        </Animated.View>
      )}
    </View>
  );
}
