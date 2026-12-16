// Yangi parol qoidasi — backend security.validate_password_strength va veb-panel bilan bir xil.
// Harflar faqat ingliz alifbosidan (A-Z, a-z); kamida bitta harf va bitta raqam; belgilar (!@#-_) mumkin.
import { t } from './i18n';

export const passwordRuleText = () =>
  t("Kamida 8 belgi: ingliz harflari (A-Z, a-z) va raqamlar (0-9) aralash bo'lsin — faqat harf yoki faqat raqam bo'lmaydi");

/** Bo'sh parol — bu yerda xato emas (majburiyligini ekran o'zi tekshiradi) */
export function passwordProblem(pw: string): string | null {
  if (!pw) return null;
  if (pw.length < 8) return t("Parol kamida 8 belgidan iborat bo'lsin");
  if (pw.length > 128) return t("Parol juda uzun");
  if (/[\p{L}\p{N}]/u.test(pw.replace(/[\x00-\x7F]/g, '')))
    return t("Parolda faqat ingliz harflari (A-Z, a-z) bo'lsin — kirill yoki boshqa harflar ishlatilmaydi");
  if (!(/[A-Za-z]/.test(pw) && /[0-9]/.test(pw))) return t("Parolda kamida bitta ingliz harfi (A-Z) va bitta raqam (0-9) bo'lsin");
  return null;
}
