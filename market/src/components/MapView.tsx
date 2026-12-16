// Leaflet + OpenStreetMap. Pinlar — "★ 4,9" yorliqlari (Chronix ranglarida).
// Yaqin pinlar (ekranda CLUSTER_PX dan yaqin) bitta "N" doirasiga birlashadi: bosilsa xarita o'sha joyga yaqinlashadi;
// bir nuqtadagi (yaqinlashtirib ajratib bo'lmaydigan) muassasalar uchun — ro'yxat oynasi.
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { LocateFixed, Loader2 } from "lucide-react";
import { useEffect, useRef } from "react";

import { t } from "../i18n";

export type Pin = { id: number; lat: number; lng: number; label: string; slug?: string; name?: string };

const CLUSTER_PX = 46;

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));

export type Me = { lat: number; lng: number; accuracy?: number };

export function MapView({ pins, center, active, onSelect, onMoveEnd, className = "", zoom = 12, me, onLocate, locating }: {
  pins: Pin[]; center: [number, number]; active?: number | null; onSelect?: (p: Pin) => void;
  onMoveEnd?: (c: { lat: number; lng: number }) => void; className?: string; zoom?: number;
  me?: Me | null;                        // foydalanuvchi turgan joy: ko'k nuqta + aniqlik doirasi
  onLocate?: () => void; locating?: boolean;   // "Mening joyim" tugmasi
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const markers = useRef(new Map<number, L.Marker>());      // pin id -> u ko'rinib turgan marker (yakka yoki guruh)
  const moveCb = useRef(onMoveEnd);
  moveCb.current = onMoveEnd;
  const pinsRef = useRef(pins);
  pinsRef.current = pins;
  const selectRef = useRef(onSelect);
  selectRef.current = onSelect;
  const activeRef = useRef(active);
  activeRef.current = active;
  const meLayer = useRef<L.LayerGroup | null>(null);

  const highlight = () => {
    const seen = new Set<L.Marker>();
    markers.current.forEach((mk) => {
      if (seen.has(mk)) return;
      seen.add(mk);
      mk.getElement()?.querySelector(".chx-pin")?.classList.remove("on");
      mk.setZIndexOffset(0);
    });
    const a = activeRef.current;
    const mk = a != null ? markers.current.get(a) : undefined;
    if (mk) {
      mk.getElement()?.querySelector(".chx-pin")?.classList.add("on");
      mk.setZIndexOffset(1000);
    }
  };

  const render = () => {
    const m = map.current, g = layer.current;
    if (!m || !g) return;
    g.clearLayers();
    markers.current.clear();
    const z = m.getZoom();
    // Ochko'z guruhlash: har pin eng yaqin mavjud guruhga (markazidan CLUSTER_PX ichida) qo'shiladi
    const groups: { pt: L.Point; items: Pin[] }[] = [];
    for (const p of pinsRef.current) {
      const pt = m.project([p.lat, p.lng], z);
      let best: (typeof groups)[number] | null = null;
      let bestD = CLUSTER_PX;
      for (const gr of groups) {
        const d = gr.pt.distanceTo(pt);
        if (d < bestD) { best = gr; bestD = d; }
      }
      if (best) best.items.push(p);
      else groups.push({ pt, items: [p] });
    }
    for (const gr of groups) {
      if (gr.items.length === 1) {
        const p = gr.items[0];
        const icon = L.divIcon({ className: "", html: `<span class="chx-pin" data-id="${p.id}">${esc(p.label)}</span>`, iconSize: [0, 0] });
        const mk = L.marker([p.lat, p.lng], { icon, riseOnHover: true, title: p.name ?? "" }).addTo(g);
        mk.on("click", () => selectRef.current?.(p));
        markers.current.set(p.id, mk);
        continue;
      }
      const lat = gr.items.reduce((s, p) => s + p.lat, 0) / gr.items.length;
      const lng = gr.items.reduce((s, p) => s + p.lng, 0) / gr.items.length;
      const n = gr.items.length;
      const icon = L.divIcon({ className: "", html: `<span class="chx-pin chx-cluster" aria-label="${n}">${n}</span>`, iconSize: [0, 0] });
      const mk = L.marker([lat, lng], { icon, riseOnHover: true, title: gr.items.map((p) => p.name ?? "").filter(Boolean).join(", ") }).addTo(g);
      const bounds = L.latLngBounds(gr.items.map((p) => [p.lat, p.lng] as [number, number]));
      mk.on("click", () => {
        const target = Math.min(m.getBoundsZoom(bounds, false, L.point(60, 60)), m.getMaxZoom());
        if (target > z) { m.flyToBounds(bounds, { padding: [60, 60], maxZoom: target, duration: 0.5 }); return; }
        // Yaqinlashtirib ajratib bo'lmaydi (bir binoda) — ro'yxat
        const html = `<div class="chx-list">${gr.items.map((p) =>
          `<button type="button" data-id="${p.id}"><b>${esc(p.name ?? p.label)}</b><span>${esc(p.label)}</span></button>`).join("")}</div>`;
        const pop = L.popup({ closeButton: true, autoPan: true, offset: [0, -8] }).setLatLng([lat, lng]).setContent(html).openOn(m);
        pop.getElement()?.querySelectorAll<HTMLButtonElement>("button[data-id]").forEach((b) =>
          b.addEventListener("click", () => {
            const p = gr.items.find((x) => x.id === Number(b.dataset.id));
            if (p) { m.closePopup(); selectRef.current?.(p); }
          }));
      });
      for (const p of gr.items) markers.current.set(p.id, mk);
    }
    highlight();
  };

  useEffect(() => {
    if (!box.current || map.current) return;
    const m = L.map(box.current, { zoomControl: true, scrollWheelZoom: true, attributionControl: true }).setView(center, zoom);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(m);
    meLayer.current = L.layerGroup().addTo(m);
    layer.current = L.layerGroup().addTo(m);
    m.on("moveend", () => { const c = m.getCenter(); moveCb.current?.({ lat: c.lat, lng: c.lng }); });
    m.on("zoomend", render);
    map.current = m;
    render();
    // Konteyner o'lchami o'zgarsa (oyna kengaydi, xarita ko'rsatildi) — kulrang bo'sh joy qolmasin
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(box.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => { map.current?.setView(center, map.current.getZoom()); }, [center[0], center[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { render(); }, [pins]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { highlight(); }, [active]); // eslint-disable-line react-hooks/exhaustive-deps

  // "Siz shu yerdasiz": aniqlik doirasi (juda katta bo'lsa chizilmaydi) + ko'k nuqta
  useEffect(() => {
    const g = meLayer.current;
    if (!g) return;
    g.clearLayers();
    if (!me) return;
    if (me.accuracy && me.accuracy > 30 && me.accuracy < 5000) {
      L.circle([me.lat, me.lng], { radius: me.accuracy, color: "#1f5bff", weight: 1, opacity: 0.35, fillColor: "#1f5bff",
        fillOpacity: 0.08, interactive: false }).addTo(g);
    }
    L.marker([me.lat, me.lng], {
      icon: L.divIcon({ className: "", html: '<span class="chx-me" aria-hidden="true"></span>', iconSize: [0, 0] }),
      interactive: true, keyboard: false, title: t("Siz shu yerdasiz"), zIndexOffset: 1000,   // pinlar ustida: joy aniqlanganda xarita yaqinlashadi, pinlar ajralib turadi
    }).bindTooltip(t("Siz shu yerdasiz"), { direction: "top", offset: [0, -12] }).addTo(g);
    // Joy aniqlandi — yaqinlashtiramiz: atrofdagi pinlar ajraladi, nuqta guruh ostida qolib ketmaydi
    const m = map.current;
    if (m) m.setView([me.lat, me.lng], Math.max(m.getZoom(), 14));
  }, [me?.lat, me?.lng, me?.accuracy]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className={`relative z-0 ${className}`}>
      <div ref={box} className="h-full w-full" />
      {onLocate && (
        <button type="button" disabled={locating} onClick={() => {
          // Joy ma'lum bo'lsa darhol unga qaytamiz (surilgan xarita ham), so'ng aniqroq joy so'raladi
          const m = map.current;
          if (m && me) m.setView([me.lat, me.lng], Math.max(m.getZoom(), 14));
          onLocate();
        }} aria-label={t("Mening joyim")} title={t("Mening joyim")}
          className="absolute bottom-6 right-3 z-[450] flex h-11 w-11 items-center justify-center rounded-full bg-white text-brand shadow-lg ring-1 ring-black/10 hover:bg-soft disabled:opacity-70">
          {locating ? <Loader2 size={20} className="animate-spin" /> : <LocateFixed size={20} />}
        </button>
      )}
    </div>
  );
}
