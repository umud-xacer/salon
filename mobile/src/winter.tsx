// Yangi yil splash'i (TZ 2026-12-15): tushuvchi qor va mavsum belgisi.
//
// Qor — BITTA Animated.Value (0→1, 12 s, cheksiz) va to'liq native driver: har bir parcha shu qiymatdan
// o'z tezligi (1–3 marta/davr), fazasi va tebranishi bilan translateY/translateX/rotate hisoblaydi. JS har kadrda
// ishlamaydi — ilova ochilayotganda JS band bo'lsa ham qor qotmaydi. Faqat transform (opacity — o'zgarmas).
// Rejim (src/motion.ts): full — 34 parcha; lite (kuchsiz qurilma) — 14; off ("Animatsiyani kamaytirish") —
// parchalar joyida turadi, harakatsiz.
import { useEffect, useMemo, useRef } from 'react';
import { Animated, Easing, Image, StyleSheet, View, useWindowDimensions } from 'react-native';

import type { MotionMode } from './motion';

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

export function Snowfall({ mode }: { mode: MotionMode }) {
  const { width, height } = useWindowDimensions();
  const flakes = useMemo(() => makeFlakes(mode === 'full' || mode === 'off' ? 34 : 14), [mode]);
  const clock = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (mode === 'off') return;
    const anim = Animated.loop(Animated.timing(clock, {
      toValue: 1, duration: PERIOD, easing: Easing.linear, useNativeDriver: true, isInteraction: false,
    }));
    anim.start();
    return () => anim.stop();
  }, [clock, mode]);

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
        const style = { position: 'absolute' as const, left: f.x * width - f.size / 2, top: 0, width: f.size, height: f.size,
          opacity: f.alpha, transform };
        return f.sprite
          ? <Animated.Image key={i} source={require('../assets/brand/snowflake.png')} style={style} />
          : <Animated.View key={i} style={[style, { borderRadius: f.size, backgroundColor: '#EAF2FF' }]} />;
      })}
    </View>
  );
}
