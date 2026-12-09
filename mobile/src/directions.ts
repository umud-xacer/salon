// "Yo'nalish" — yagona joy. Masofa ham, navigator ham aynan bir xil nuqtadan (bazadagi lat/lng) hisoblanadi.
// Muhim: navigatorga faqat sof koordinata yuboriladi. Avval geo:...?q=lat,lng(Nom) yuborilardi — ba'zi
// ilovalar (Yandex, 2GIS) qavsdagi nomni matn bo'yicha qidirib, shu nomdagi BOSHQA filialga (boshqa
// tuman, 20+ km) marshrut qurardi. Endi nom yuborilmaydi.
import { Alert, Linking, Platform } from 'react-native';

import { t } from './i18n';

/** Nuqta O'zbekiston hududidami (bazadagi CHECK bilan bir xil: sql/076). (0,0), almashgan lat/lng — yo'q */
export function validPoint(lat: number | null | undefined, lng: number | null | undefined): lat is number {
  return typeof lat === 'number' && typeof lng === 'number' && Number.isFinite(lat) && Number.isFinite(lng)
    && lat >= 37 && lat <= 46 && lng >= 55 && lng <= 74;
}

export function openDirections(p: { lat: number | null | undefined; lng: number | null | undefined; address?: string | null; city?: string | null }) {
  const fail = () => Alert.alert(t("Xaritani ochib bo'lmadi"), t("Muassasaning manzili xaritada belgilanmagan"));
  if (validPoint(p.lat, p.lng)) {
    const point = `${p.lat.toFixed(6)},${(p.lng as number).toFixed(6)}`;
    // Brauzerdagi zaxira ham marshrut: Google Maps "dir" — manzil emas, aynan koordinata
    const web = `https://www.google.com/maps/dir/?api=1&destination=${point}`;
    const app = Platform.OS === 'ios' ? `https://maps.apple.com/?daddr=${point}` : `geo:${point}?q=${point}`;
    Linking.openURL(app).catch(() => Linking.openURL(web)).catch(fail);
    return;
  }
  // Nuqta yo'q yoki noto'g'ri — noto'g'ri joyga yubormaymiz: manzil matni bo'yicha qidiruv
  const text = [p.address, p.city].filter(Boolean).join(', ').trim();
  if (!text) { fail(); return; }
  const q = encodeURIComponent(text);
  const app = Platform.OS === 'ios' ? `https://maps.apple.com/?q=${q}` : `geo:0,0?q=${q}`;
  Linking.openURL(app).catch(() => Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${q}`)).catch(fail);
}
