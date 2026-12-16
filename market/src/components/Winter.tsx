// Yangi yil bezagi (TZ 2026-12-16): chronix.uz bosh sahifa hero'sida qor yog'ishi va qidiruv qatori ustida qor uyumi.
// Andoza: CodePen'dagi qatlamli SVG qor uyumlari va "parallax" qor (uzoq/o'rta/yaqin qatlam), Shopify'dagi
// "qor bilan qoplangan kartochka" usuli (qor qatlami element USTIDA, bosishga ta'sir qilmaydi).
//
// Qoidalar: faqat 10-dekabr – 14-yanvar (mobil ilova bilan bir xil); pointer-events: none, aria-hidden;
// prefers-reduced-motion — qor harakatsiz (bitta kadr), uyum darhol tayyor, uchqunlar yo'q;
// unumdorlik — bitta canvas, oldindan chizilgan parcha rasmlari, DPR ≤ 2, hero ko'rinmasa yoki tab yashirin
// bo'lsa requestAnimationFrame to'xtaydi.
import { useEffect, useMemo, useRef, useState } from "react";

export function isWinter(now = new Date()): boolean {
  const m = now.getMonth() + 1;
  const d = now.getDate();
  return (m === 12 && d >= 10) || (m === 1 && d <= 14);
}

function useReducedMotion() {
  const [r, setR] = useState(() => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    if (!mq) return;
    const f = () => setR(mq.matches);
    mq.addEventListener?.("change", f);
    return () => mq.removeEventListener?.("change", f);
  }, []);
  return !!r;
}

type Flake = { x: number; y: number; r: number; vy: number; sway: number; phase: number; freq: number; a: number; spin: number; rot: number; crystal: boolean };

function sprite(r: number, crystal: boolean): HTMLCanvasElement {
  const s = Math.ceil(r * 2 + 4);
  const c = document.createElement("canvas");
  c.width = c.height = s * 2;
  const g = c.getContext("2d")!;
  g.scale(2, 2);
  const m = s / 2;
  if (crystal) {
    g.strokeStyle = "rgba(255,255,255,0.95)";
    g.lineWidth = Math.max(0.8, r / 5);
    g.lineCap = "round";
    for (let k = 0; k < 6; k++) {
      const a = (Math.PI / 3) * k;
      const ex = m + Math.cos(a) * r, ey = m + Math.sin(a) * r;
      g.beginPath(); g.moveTo(m, m); g.lineTo(ex, ey); g.stroke();
      // kichik shoxchalar
      const bx = m + Math.cos(a) * r * 0.55, by = m + Math.sin(a) * r * 0.55;
      for (const d of [-0.6, 0.6]) {
        g.beginPath(); g.moveTo(bx, by); g.lineTo(bx + Math.cos(a + d) * r * 0.35, by + Math.sin(a + d) * r * 0.35); g.stroke();
      }
    }
  } else {
    const gr = g.createRadialGradient(m, m, 0, m, m, r);
    gr.addColorStop(0, "rgba(255,255,255,1)");
    gr.addColorStop(0.55, "rgba(240,246,255,0.85)");
    gr.addColorStop(1, "rgba(220,235,255,0)");
    g.fillStyle = gr;
    g.beginPath(); g.arc(m, m, r, 0, Math.PI * 2); g.fill();
  }
  return c;
}

/** Hero ichida (absolute, butun hero) — pastga qarab so'nadigan uch qatlamli qor */
export function HeroSnow() {
  const winter = useMemo(() => isWinter(), []);
  const reduced = useReducedMotion();
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const cv = ref.current;
    if (!winter || !cv) return;
    const ctx = cv.getContext("2d");
    if (!ctx) return;
    let w = 0, h = 0, raf = 0, last = 0, visible = true;
    let flakes: Flake[] = [];
    const sprites = new Map<string, HTMLCanvasElement>();
    const sp = (r: number, crystal: boolean) => {
      const k = `${crystal ? "c" : "d"}${Math.round(r * 2)}`;
      let s = sprites.get(k);
      if (!s) { s = sprite(Math.round(r * 2) / 2, crystal); sprites.set(k, s); }
      return s;
    };
    const make = (initial: boolean): Flake => {
      const layer = Math.random();
      const far = layer < 0.5, near = layer > 0.85;
      const r = far ? 0.8 + Math.random() * 0.9 : near ? 3.5 + Math.random() * 3 : 1.6 + Math.random() * 1.4;
      return {
        x: Math.random() * w, y: initial ? Math.random() * h : -10 - Math.random() * 40, r,
        vy: far ? 14 + Math.random() * 10 : near ? 42 + Math.random() * 22 : 24 + Math.random() * 14,
        sway: far ? 6 : near ? 22 : 12, phase: Math.random() * 6.28, freq: 0.3 + Math.random() * 0.5,
        a: far ? 0.35 + Math.random() * 0.2 : near ? 0.9 : 0.6 + Math.random() * 0.2,
        spin: (Math.random() - 0.5) * 0.8, rot: Math.random() * 6.28, crystal: near && Math.random() < 0.6,
      };
    };
    const resize = () => {
      const rect = cv.getBoundingClientRect();
      const dpr = Math.min(1.5, window.devicePixelRatio || 1);   // qor uchun 1.5 yetarli — GPU yuki kam
      w = rect.width; h = rect.height;
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = Math.round(Math.min(110, Math.max(36, w / 14)));
      flakes = Array.from({ length: n }, () => make(true));
    };
    const draw = (t: number) => {
      ctx.clearRect(0, 0, w, h);
      for (const f of flakes) {
        const fade = f.y < h * 0.55 ? 1 : Math.max(0, 1 - (f.y - h * 0.55) / (h * 0.45));
        if (fade <= 0) continue;
        const x = f.x + Math.sin(t * f.freq + f.phase) * f.sway;
        const s = sp(f.r, f.crystal);
        const size = s.width / 2;
        ctx.globalAlpha = f.a * fade;
        if (f.crystal) {
          ctx.save(); ctx.translate(x, f.y); ctx.rotate(f.rot); ctx.drawImage(s, -size / 2, -size / 2, size, size); ctx.restore();
        } else ctx.drawImage(s, x - size / 2, f.y - size / 2, size, size);
      }
      ctx.globalAlpha = 1;
    };
    const tick = (now: number) => {
      const dt = last ? Math.min(0.05, (now - last) / 1000) : 0;
      last = now;
      for (let i = 0; i < flakes.length; i++) {
        const f = flakes[i];
        f.y += f.vy * dt; f.rot += f.spin * dt;
        if (f.y > h + 10) flakes[i] = make(false);
      }
      draw(now / 1000);
      raf = requestAnimationFrame(tick);
    };
    let ready = false;    // sahifa yuklangach true bo'ladi (pastda)
    let disposed = false;
    const start = () => { if (ready && !disposed && !raf && visible && !document.hidden && !reduced) { last = 0; raf = requestAnimationFrame(tick); } };
    const stop = () => { cancelAnimationFrame(raf); raf = 0; };

    resize();
    draw(0);
    const ro = new ResizeObserver(() => { resize(); draw(0); });
    ro.observe(cv);
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) start(); else stop(); });
    io.observe(cv);
    const vis = () => (document.hidden ? stop() : start());
    document.addEventListener("visibilitychange", vis);
    // Ochilishda asosiy oqim band — qor sahifa to'liq yuklangach va bo'sh paytda boshlanadi (avval bitta harakatsiz kadr)
    const go = () => { if (ready) return; ready = true; start(); };
    const idle = (window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
    const later = () => (idle ? idle(go, { timeout: 1500 }) : window.setTimeout(go, 600));
    if (document.readyState === "complete") later(); else window.addEventListener("load", later, { once: true });
    return () => { disposed = true; stop(); ro.disconnect(); io.disconnect(); document.removeEventListener("visibilitychange", vis); window.removeEventListener("load", later); };
  }, [winter, reduced]);

  if (!winter) return null;
  return (
    <canvas ref={ref} aria-hidden className="pointer-events-none absolute inset-0 z-10 h-full w-full"
      style={{ maskImage: "linear-gradient(to bottom, #000 60%, transparent 100%)", WebkitMaskImage: "linear-gradient(to bottom, #000 60%, transparent 100%)" }} />
  );
}

const lcg = (seed: number) => () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);

/**
 * Qor uyumi chizig'i: bir necha sinus + tasodifiy shovqin yig'indisidan balandliklar (notekis, takrorlanmaydi),
 * Catmull-Rom orqali silliq cubic egri chiziq; uchlarga qarab nolga tushadi; pastda base+6 ga yopiladi.
 */
function driftPath(base: number, seed: number, step: number, amp: number, x0: number, x1: number) {
  const rnd = lcg(seed);
  const waves = [0, 1, 2].map((k) => ({ f: (1.2 + rnd() * 1.6) * (k + 1), p: rnd() * 6.28, a: 1 / (k + 1.3) }));
  const n = Math.max(6, Math.round((x1 - x0) / step));
  const pts: [number, number][] = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const edge = Math.pow(Math.sin(Math.PI * t), 0.55);
    let v = 0;
    for (const w of waves) v += w.a * (0.5 + 0.5 * Math.sin(t * Math.PI * 2 * w.f + w.p));
    v = v / 1.6 + (rnd() - 0.5) * 0.25;
    pts.push([x0 + (x1 - x0) * t, base - Math.max(0, v) * amp * edge]);
  }
  let d = `M ${x0} ${base + 6} L ${pts[0][0]} ${pts[0][1]}`;
  for (let i = 0; i < n; i++) {
    const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(n, i + 2)];
    const c1x = p1[0] + (p2[0] - p0[0]) / 6, c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6, c2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += ` C ${c1x.toFixed(1)} ${c1y.toFixed(1)} ${c2x.toFixed(1)} ${c2y.toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return `${d} L ${x1} ${base + 6} Z`;
}

/** Qidiruv qatori ustida qatlamli qor uyumi (SVG). Ota element relative bo'lishi kerak. */
export function SnowCap({ radius = 34 }: { radius?: number }) {
  const winter = useMemo(() => isWinter(), []);
  const reduced = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);

  useEffect(() => {
    const el = ref.current;
    if (!winter || !el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, [winter]);

  const H = 44;          // SVG balandligi; qator cheti y = BASE da
  const BASE = 36;
  const paths = useMemo(() => {
    if (!w) return null;
    const x0 = radius * 0.7, x1 = w - radius * 0.7;
    const rnd = lcg(9);
    const drips = [0.18, 0.33, 0.52, 0.66, 0.81].map((p) => {
      const x = x0 + (x1 - x0) * (p + (rnd() - 0.5) * 0.04), dw = 4 + rnd() * 3, dh = 5 + rnd() * 6;
      return `M ${x - dw / 2} ${BASE + 2} Q ${x - dw / 2} ${BASE + 2 + dh} ${x} ${BASE + 2 + dh} Q ${x + dw / 2} ${BASE + 2 + dh} ${x + dw / 2} ${BASE + 2} Z`;
    });
    return {
      back: driftPath(BASE - 2, 4242, 24, 26, x0 + 18, x1 - 18),
      front: driftPath(BASE + 2, 1231, 13, 22, x0, x1),
      drips,
      sparkles: [0.22, 0.47, 0.73, 0.9].map((p, i) => ({ x: x0 + (x1 - x0) * p, y: BASE - 10 - (i % 2) * 4, d: i * 0.9 })),
    };
  }, [w, radius]);

  if (!winter) return null;
  return (
    <div ref={ref} aria-hidden className={`snowcap pointer-events-none absolute inset-x-0 z-10 ${reduced ? "" : "snowcap-grow"}`}
      style={{ top: -BASE + 1, height: H }}>
      {paths && (
        <svg width={w} height={H} viewBox={`0 0 ${w} ${H}`} className="block overflow-visible">
          <defs>
            <linearGradient id="snow-front" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#ffffff" />
              <stop offset="0.55" stopColor="#f3f7fd" />
              <stop offset="0.8" stopColor="#e6eef9" />
              <stop offset="1" stopColor="#ffffff" />
            </linearGradient>
            <linearGradient id="snow-back" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#dfe9f8" />
              <stop offset="1" stopColor="#b7c8e8" />
            </linearGradient>
            <filter id="snow-blur" x="-5%" y="-50%" width="110%" height="200%"><feGaussianBlur stdDeviation="2.2" /></filter>
            <filter id="snow-shadow" x="-5%" y="-40%" width="110%" height="200%">
              <feDropShadow dx="0" dy="2" stdDeviation="2" floodColor="#0a1650" floodOpacity="0.18" />
            </filter>
          </defs>
          <path d={paths.back} fill="url(#snow-back)" />
          {/* orqa qatlam ustiga tushgan yumshoq soya (hajm) — qidiruv qatoriga tushmaydi */}
          <path d={paths.front} fill="#0a1650" opacity="0.18" transform="translate(0 -2)" filter="url(#snow-blur)" />
          <path d={paths.front} fill="url(#snow-front)" />
          <g filter="url(#snow-shadow)">
            {paths.drips.map((d, i) => <path key={i} d={d} fill="#eef3fb" />)}
          </g>
          {/* yuqori chetdagi yorug'lik */}
          <path d={paths.front} fill="none" stroke="#ffffff" strokeWidth="1" strokeOpacity="0.9" />
          {!reduced && paths.sparkles.map((s, i) => (
            <g key={i} className="snow-sparkle" style={{ animationDelay: `${s.d}s`, transformOrigin: `${s.x}px ${s.y}px` }}>
              <path d={`M ${s.x} ${s.y - 4} L ${s.x + 1} ${s.y - 1} L ${s.x + 4} ${s.y} L ${s.x + 1} ${s.y + 1} L ${s.x} ${s.y + 4} L ${s.x - 1} ${s.y + 1} L ${s.x - 4} ${s.y} L ${s.x - 1} ${s.y - 1} Z`} fill="#ffffff" />
            </g>
          ))}
        </svg>
      )}
    </div>
  );
}
