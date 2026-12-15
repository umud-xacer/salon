// Leaflet + OpenStreetMap. Pinlar — "★ 4,9" yorliqlari (Chronix ranglarida).
// Yaqin pinlar (ekranda CLUSTER_PX dan yaqin) bitta "N" doirasiga birlashadi: bosilsa xarita o'sha joyga yaqinlashadi;
// bir nuqtadagi (yaqinlashtirib ajratib bo'lmaydigan) muassasalar uchun — ro'yxat oynasi.
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef } from "react";

export type Pin = { id: number; lat: number; lng: number; label: string; slug?: string; name?: string };

const CLUSTER_PX = 46;

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));

export function MapView({ pins, center, active, onSelect, onMoveEnd, className = "", zoom = 12 }: {
  pins: Pin[]; center: [number, number]; active?: number | null; onSelect?: (p: Pin) => void;
  onMoveEnd?: (c: { lat: number; lng: number }) => void; className?: string; zoom?: number;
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
    layer.current = L.layerGroup().addTo(m);
    m.on("moveend", () => { const c = m.getCenter(); moveCb.current?.({ lat: c.lat, lng: c.lng }); });
    m.on("zoomend", render);
    map.current = m;
    render();
    return () => { m.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => { map.current?.setView(center, map.current.getZoom()); }, [center[0], center[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { render(); }, [pins]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { highlight(); }, [active]); // eslint-disable-line react-hooks/exhaustive-deps

  return <div ref={box} className={`z-0 ${className}`} />;
}
