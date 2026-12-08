// Yo'nalish (kategoriya) belgilari: slug yoki nom bo'yicha
import { Category } from './api';
import { IconName } from './ui';

const CATEGORY_ICONS: [RegExp, IconName][] = [
  [/face|^yuz|chistk/i, 'chronix-face-care'],
  [/barber/i, 'cut-outline'],
  [/pharm|dorixona|apteka/i, 'medical-outline'],
  [/^ent$|otorino|^lor/i, 'ear-outline'],
  [/clinic|klinika|stomat|dent/i, 'medkit-outline'],
  [/spa|massaj|massage/i, 'leaf-outline'],
  [/kosmet|cosmet/i, 'sparkles-outline'],
  [/nail|tirnoq|manik/i, 'hand-left-outline'],
  [/fitness|sport/i, 'barbell-outline'],
  [/salon|beauty|go'zal/i, 'color-wand-outline'],
];

export const categoryIcon = (c: Category): IconName =>
  CATEGORY_ICONS.find(([re]) => re.test(c.slug) || re.test(c.name_uz))?.[1] ?? 'grid-outline';

/** Yo'nalish ranglari: [yorug' fon, yorug' belgi, tungi fon, tungi belgi] */
const TINTS: [RegExp, [string, string, string, string]][] = [
  [/face|^yuz|chistk/i, ['#FFEDE4', '#C2553A', 'rgba(255,160,120,0.14)', '#FFB596']],
  [/barber/i, ['#ECEDEF', '#2A2D34', 'rgba(255,255,255,0.08)', '#D5D8DE']],
  [/^ent$|otorino|^lor/i, ['#E0F5F1', '#0E7C6B', 'rgba(80,210,190,0.12)', '#7FDCCB']],
  [/clinic|klinika|stomat|dent/i, ['#E3EEFF', '#1A5CE6', 'rgba(127,162,255,0.14)', '#9CB8FF']],
  [/spa|massaj|massage/i, ['#F6EEDF', '#8A6232', 'rgba(232,200,150,0.12)', '#E3C79A']],
  [/pharm|dorixona|apteka/i, ['#E6F4EC', '#0B7A50', 'rgba(95,211,162,0.12)', '#5FD3A2']],
  [/salon|beauty|go'zal|kosmet|nail/i, ['#FDE7F0', '#B0447A', 'rgba(240,120,170,0.14)', '#F59AC1']],
];

export function categoryTint(c: Category, dark: boolean): { bg: string; fg: string } {
  const t = TINTS.find(([re]) => re.test(c.slug) || re.test(c.name_uz))?.[1] ?? ['#EEF1F7', '#3A4250', 'rgba(255,255,255,0.08)', '#C9D0DC'];
  return dark ? { bg: t[2], fg: t[3] } : { bg: t[0], fg: t[1] };
}

/** Bosh sahifa kataklari uchun qisqa nom (tor katakda so'z bo'linmasin) */
const SHORT: [RegExp, string, string][] = [
  [/face|^yuz|chistk/i, 'Kosmetolog', 'Косметолог'],
  [/barber/i, "Barber", 'Барбер'],
  [/^ent$|otorino|^lor/i, 'LOR', 'ЛОР'],
  [/dent|stomat/i, 'Stomatolog', 'Стоматолог'],
  [/spa|massaj|massage/i, 'SPA', 'SPA'],
  [/pharm|dorixona|apteka/i, 'Dorixona', 'Аптека'],
  [/clinic|klinika/i, 'Klinika', 'Клиника'],
  [/salon|beauty|go'zal/i, "Go'zallik", 'Красота'],
];

export function categoryShort(c: Category, lang: 'uz' | 'ru'): string | null {
  const hit = SHORT.find(([re]) => re.test(c.slug) || re.test(c.name_uz));
  return hit ? (lang === 'ru' ? hit[2] : hit[1]) : null;
}

/** Xarita belgisi uchun yo'nalish turi (WebView ichidagi SVG ikonka kaliti) va ranglari — rasm/logo bo'lmasa */
const MAP_KINDS: [RegExp, string][] = [
  [/face|^yuz|chistk/i, 'face'],
  [/barber/i, 'barber'],
  [/pharm|dorixona|apteka/i, 'pharmacy'],
  [/^ent$|otorino|^lor/i, 'ent'],
  [/clinic|klinika|stomat|dent/i, 'clinic'],
  [/spa|massaj|massage/i, 'spa'],
  [/kosmet|cosmet/i, 'cosmetic'],
  [/nail|tirnoq|manik/i, 'nail'],
  [/fitness|sport/i, 'fitness'],
  [/salon|beauty|go'zal/i, 'beauty'],
];

export function mapKind(slug: string | undefined, name: string): { k: string; fg: string; bg: string } {
  const c: Category = { id: 0, slug: slug ?? '', name_uz: name };
  const k = MAP_KINDS.find(([re]) => re.test(c.slug) || re.test(c.name_uz))?.[1] ?? 'other';
  const { fg, bg } = categoryTint(c, false);
  return { k, fg, bg };
}
