// "Yuz chistkasi va parvarishi" yo'nalishi belgisi (o'zimiz chizgan, 2026-12-08): sochi tepaga yig'ilgan, xotirjam
// tabassumli yuz va yaltiroq yulduzcha. Lucide uslubida (24x24, stroke 2) — paneldagi boshqa belgilar bilan bir xil.
// Xuddi shu chizma: mobile/src/OsmMap.tsx (xarita), mobile/assets/icons/face-care*.png (ilova).
import { createLucideIcon, type IconNode } from "lucide-react";

const node: IconNode = [
  ["circle", { cx: "10", cy: "2.9", r: "1.5", key: "fc0" }],
  ["path", { d: "M3 13.5V12a7 7 0 0 1 14 0v1.5", key: "fc1" }],
  ["path", { d: "M3.6 13.5c0 4.5 2.9 8 6.4 8s6.4-3.5 6.4-8", key: "fc2" }],
  ["path", { d: "M3.6 12.8c3 0 5.4-1.6 6.9-4.3 1.1 2.3 3.2 3.8 5.9 4.3", key: "fc3" }],
  ["path", { d: "M20 1.6c.3 1.75.95 2.4 2.7 2.7-1.75.3-2.4.95-2.7 2.7-.3-1.75-.95-2.4-2.7-2.7 1.75-.3 2.4-.95 2.7-2.7z", key: "fc4" }],
  ["path", { d: "M21.6 10.6h.01", key: "fc5" }],
  ["path", { d: "M7.3 15.2h.01M12.7 15.2h.01", key: "fc6" }],
  ["path", { d: "M8.3 18c1 .75 2.4.75 3.4 0", key: "fc7" }],
];

export const FaceCare = createLucideIcon("face-care", node);
