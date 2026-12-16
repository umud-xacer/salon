// Parol maydoni: o'ng tomonda "ko'z" — bosilsa yozilgan parol ochiq ko'rinadi (xato terishning oldini oladi).
import { Eye, EyeOff } from "lucide-react";
import { useState, type FormEvent, type InputHTMLAttributes } from "react";

import { t } from "../i18n";
/** Yangi parol qoidasi (backend security.validate_password_strength bilan bir xil). Bo'sh — bu yerda xato emas. */
export function passwordProblem(pw: string): string | null {
  if (!pw) return null;
  if (pw.length < 8) return t("Parol kamida 8 belgidan iborat bo'lsin");
  if (pw.length > 128) return t("Parol juda uzun");
  if (/[^\x00-\x7F]/.test(pw) && /[\p{L}\p{N}]/u.test(pw.replace(/[\x00-\x7F]/g, "")))
    return t("Parolda faqat ingliz harflari (A-Z, a-z) bo'lsin — kirill yoki boshqa harflar ishlatilmaydi");
  if (!(/[A-Za-z]/.test(pw) && /[0-9]/.test(pw))) return t("Parolda kamida bitta ingliz harfi (A-Z) va bitta raqam (0-9) bo'lsin");
  return null;
}

/** Yangi parol maydoniga: brauzer formasi qoidaga mos bo'lmagan parolni yubormaydi (sababini o'zi ko'rsatadi) */
export function checkNewPassword(e: FormEvent<HTMLInputElement>) {
  e.currentTarget.setCustomValidity(passwordProblem(e.currentTarget.value) ?? "");
}

/** Maydon ostidagi matn: qoida; parol mos kelmasa — sababi qizil rangda */
export function PasswordHint({ value }: { value: string }) {
  const p = passwordProblem(value);
  return (
    <span className={`mt-1 block text-xs ${p ? "text-red-600" : "text-slate-500"}`}>
      {p ?? t("Kamida 8 belgi: ingliz harflari (A-Z, a-z) va raqamlar (0-9) aralash bo'lsin — faqat harf yoki faqat raqam bo'lmaydi")}
    </span>
  );
}

export function PasswordField({ className = "", ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const [shown, setShown] = useState(false);
  return (
    <span className="relative mt-1 block">
      <input {...props} type={shown ? "text" : "password"} className={`${className} mt-0 pr-10`} />
      <button type="button" onClick={() => setShown(!shown)}
        aria-label={shown ? t("Parolni yashirish") : t("Parolni ko'rsatish")} title={shown ? t("Yashirish") : t("Ko'rsatish")}
        className="absolute inset-y-1 right-1 flex w-9 items-center justify-center rounded-lg text-slate-400 transition hover:bg-slate-100 hover:text-slate-700">
        {shown ? <EyeOff size={18} aria-hidden /> : <Eye size={18} aria-hidden />}
      </button>
    </span>
  );
}
