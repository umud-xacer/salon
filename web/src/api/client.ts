// API bilan yagona aloqa nuqtasi. Access token xotirada, refresh token localStorage'da.
import type { LoginResponse } from "./types";
import { t } from "../i18n";
import { reportNetworkError, reportReachable } from "./connection";

const BASE = "/api/v1";
const REFRESH_KEY = "chronix.refresh";

let accessToken: string | null = null;
let onSessionLost: () => void = () => {};

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

/** fetch + aloqa holati: tarmoq xatosi "Internet aloqasi yo'q" bo'ladi (brauzerning "Failed to fetch" emas) */
async function netFetch(input: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(input, init);
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    reportNetworkError();
    throw new ApiError(0, "network", "Internet aloqasi yo'q");
  }
  reportReachable();
  return res;
}

export function setSessionLostHandler(handler: () => void) {
  onSessionLost = handler;
}

function readRefresh(): string | null {
  try {
    return localStorage.getItem(REFRESH_KEY);
  } catch {
    return null;
  }
}

function writeRefresh(token: string | null) {
  try {
    if (token) localStorage.setItem(REFRESH_KEY, token);
    else localStorage.removeItem(REFRESH_KEY);
  } catch {
    // Saqlab bo'lmasa, sessiya faqat shu oynada yashaydi
  }
}

export function storeSession(tokens: { access_token: string; refresh_token: string }) {
  accessToken = tokens.access_token;
  writeRefresh(tokens.refresh_token);
}

// Tibbiy anketa qoralamalari (ClientMedical: "form-draft:*") — chiqishda o'chiriladi, umumiy kompyuterda qolmaydi.
// localStorage ham tozalanadi: eski versiya qoralamalarni o'sha yerda saqlagan.
function clearFormDrafts() {
  for (const store of [sessionStorage, localStorage]) {
    try {
      for (let i = store.length - 1; i >= 0; i--) {
        const k = store.key(i);
        if (k?.startsWith("form-draft:")) store.removeItem(k);
      }
    } catch { /* xotira yopiq — tozalanadigan narsa yo'q */ }
  }
}

export function clearSession() {
  accessToken = null;
  writeRefresh(null);
  clearFormDrafts();
}

export function hasSession() {
  return accessToken !== null || readRefresh() !== null;
}

async function parseError(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => null);
  const detail = body?.detail;
  if (detail && typeof detail === "object" && "message" in detail) {
    return new ApiError(res.status, detail.code ?? "error", detail.message);
  }
  // Maydon tekshiruvi xatosi (422): birinchi sababni ko'rsatamiz
  if (Array.isArray(detail) && typeof detail[0]?.msg === "string") {
    return new ApiError(res.status, "validation", detail[0].msg.replace(/^Value error, /, ""));
  }
  return new ApiError(res.status, "error", t("So'rov bajarilmadi. Qayta urinib ko'ring."));
}

async function doRefresh(): Promise<boolean> {
  const token = readRefresh();
  if (!token) return false;
  const res = await netFetch(`${BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: token }),
  });
  if (!res.ok) {
    if (res.status === 401 || res.status === 403) clearSession();
    return false;
  }
  storeSession(await res.json());
  return true;
}

let refreshing: Promise<boolean> | null = null;

// Refresh token bir martalik: bir nechta so'rov ham, ikkita varaq ham uni bir vaqtda ishlatmasin
function refreshOnce(): Promise<boolean> {
  refreshing ??= (navigator.locks ? navigator.locks.request("chronix-refresh", doRefresh) : doRefresh()).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers);
  // FormData chegarasini brauzer o'zi qo'yadi
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  return netFetch(BASE + path, { ...init, headers });
}

async function authed(path: string, init: RequestInit): Promise<Response> {
  if (!accessToken && readRefresh()) await refreshOnce();
  let res = await send(path, init);
  if (res.status === 401 && (await refreshOnce())) res = await send(path, init);
  if (res.status === 401) {
    clearSession();
    onSessionLost();
  }
  if (!res.ok) throw await parseError(res);
  return res;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await authed(path, init);
  if (res.status === 204) return undefined as T;
  return res.json();
}

/** Fayl (masalan, Excel hisobot) — token bilan olib, brauzerda saqlash oynasini ochadi. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const blob = await (await authed(path, {})).blob();
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

/** Himoyalangan rasm (masalan, bemor rentgeni) — token bilan olinadi, <img> uchun vaqtinchalik blob: manzil. */
export async function apiBlobUrl(path: string): Promise<string> {
  return URL.createObjectURL(await (await authed(path, {})).blob());
}

export const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

export function uploadFile<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  return api<T>(path, { method: "POST", body: form });
}

export async function publicPost<T>(path: string, body: unknown): Promise<T> {
  const res = await netFetch(BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

// linkToken — Google hisobini shu kirishda bog'lash (panelda birinchi marta "Google orqali" bosilganda)
// Super Admin: parol to'g'ri bo'lsa token emas — need_2fa (kod Telegramga yuborildi, sql/065)
// targets — kod borishi mumkin bo'lgan Telegramlar (yashirilgan raqamlar); sent=false — avval raqam tanlanadi
export type TwoFactor = { need_2fa: true; challenge: string; expires_in: number; resend_in: number; targets?: string[]; sent?: boolean };

export const loginWithPassword = (phone: string, password: string, linkToken?: string | null) =>
  publicPost<LoginResponse | TwoFactor>("/auth/login", { phone, password, link_token: linkToken ?? undefined });

export const twofaVerify = (challenge: string, code: string) =>
  publicPost<LoginResponse>("/auth/2fa/verify", { challenge, code });

export const twofaResend = (challenge: string, target?: number) =>
  publicPost<TwoFactor>("/auth/2fa/resend", { challenge, target });

export const requestOtp = (phone: string) =>
  publicPost<{ expires_in: number; dev_code: string | null }>("/auth/otp/request", { phone });

export const verifyOtp = (phone: string, code: string, linkToken?: string | null) =>
  publicPost<LoginResponse>("/auth/otp/verify", { phone, code, link_token: linkToken ?? undefined });

// ─── Telegram va Google orqali kirish (panel: yangi mijoz yaratilmaydi, faqat direktor/xodim) ──
export type LoginMethods = { login_methods?: { sms?: boolean; telegram: boolean; google: boolean }; google_web_client_id?: string | null };

export async function loginMethods(): Promise<LoginMethods> {
  const res = await netFetch(BASE + "/catalog/app-info");
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export const telegramStart = () =>
  publicPost<{ nonce: string; url: string; expires_in: number }>("/auth/telegram/start", {});

export const telegramPoll = (nonce: string) =>
  publicPost<{ status: "pending" | "ok"; login: LoginResponse | null }>("/auth/telegram/poll", { nonce, panel: true });

export const googleLogin = (idToken: string) =>
  publicPost<{ need_phone: boolean; link_token: string | null; login: LoginResponse | null }>("/auth/google", { id_token: idToken, panel: true });

export async function logout() {
  const token = readRefresh();
  clearSession();
  if (token) {
    await fetch(`${BASE}/auth/logout`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: token }),
    }).catch(() => {});
  }
}

/** Kirmagan foydalanuvchi uchun ochiq GET (ro'yxatdan o'tish: viloyatlar, yo'nalishlar) */
export async function publicGet<T>(path: string): Promise<T> {
  const res = await netFetch(BASE + path);
  if (!res.ok) throw await parseError(res);
  return res.json();
}
