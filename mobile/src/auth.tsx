import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { track } from './analytics';
import { api, ApiError, clearTokens, getRefreshToken, loadTokens, LoginOut, Me, readMeCache, saveMeCache, saveTokens, setSessionLostHandler } from './api';
import { onReconnect } from './connection';
import { bioAsked, bioKind } from './biometric';
import { registerForPush, unregisterPush } from './notifications';
import { getRole, Role, saveRole } from './role';
import { resetStaffNotices } from './staffNotices';
import { afterSplash } from './startup';

import { t } from "./i18n";

/** Kirgandan keyingi bosqich: yangi mijoz — profil, so'ng (qurilmada bo'lsa) Face ID taklifi */
export type Setup = 'profile' | 'biometric' | null;

type Auth = {
  me: Me | null;
  ready: boolean;
  /** "Men mijozman" / "Men xodimman" tanlovi. null — tanlov ekrani ochiladi */
  role: Role | null;
  chooseRole: (r: Role | null) => Promise<void>;
  setup: Setup;
  setSetup: (s: Setup) => void;
  /** role berilsa — sessiya shu rol bilan saqlanadi (xodim kirishi 'staff') */
  signIn: (login: LoginOut, role?: Role) => Promise<void>;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
};

const AuthContext = createContext<Auth>(null as unknown as Auth);

export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [setup, setSetup] = useState<Setup>(null);
  const [role, setRole] = useState<Role | null>(getRole);

  const chooseRole = useCallback(async (r: Role | null) => {
    await saveRole(r);
    setRole(r);
  }, []);

  const load = useCallback(async () => {
    const m = await api<Me>('/auth/me');
    // Yangilanishdan oldingi sessiya (rol saqlanmagan): muassasa a'zosi — xodim kabineti, qolganlar — mijoz
    if (!getRole()) await chooseRole(m.workspace === 'business' ? 'staff' : 'client');
    // Rol himoyasi: xodim sessiyasi faqat muassasa a'zosiga (a'zolik o'chirilgan bo'lsa — mijoz rejimi)
    else if (getRole() === 'staff' && m.workspace !== 'business') await chooseRole('client');
    // Ism kiritilmagan mijoz (yangi yoki oqim yarim qolgan) — avval profil ekrani
    if (getRole() === 'client' && m.workspace === 'client' && !m.user.full_name?.trim()) setSetup('profile');
    setMe(m);
    void saveMeCache(m);
    // Ruxsat oynasi va tarmoq — ochilish animatsiyasidan keyin
    afterSplash(() => { registerForPush().catch((e) => console.warn(t("Push ro'yxatdan o'tmadi"), e)); }, 1500);
  }, [chooseRole]);

  useEffect(() => {
    setSessionLostHandler(() => setMe(null));
    (async () => {
      try {
        if (await loadTokens()) await load();
      } catch (e) {
        // Internet yo'q, lekin sessiya bor: oxirgi saqlangan holat bilan ochiladi (kirish ekrani emas), aloqa
        // tiklanishi bilan serverdan qayta o'qiladi. Sessiya tugagan bo'lsa (401) — kirish ekrani, avvalgidek.
        const cached = e instanceof ApiError && e.code === 'network' ? await readMeCache() : null;
        if (cached) {
          setMe(cached);
          const off = onReconnect(() => { off(); load().catch(() => {}); });
        }
      } finally {
        setReady(true);
      }
    })();
  }, [load]);

  // Ilovaga qaytilganda huquq/modul/a'zolikni yangilash: direktor huquq bersa yoki modul yoqsa, xodimga ilovani
  // to'liq yopib-ochmasdan ko'rinsin (avval /auth/me faqat ishga tushishda o'qilardi). Ko'pi bilan 30 soniyada bir.
  const lastMe = useRef(0);
  const hasMe = !!me;
  useEffect(() => {
    if (!hasMe) return;
    lastMe.current = Date.now();
    const sub = AppState.addEventListener('change', (st) => {
      if (st !== 'active' || Date.now() - lastMe.current < 30_000) return;
      lastMe.current = Date.now();
      api<Me>('/auth/me').then(setMe).catch(() => {});      // xato (tarmoq) — eski holat qoladi
    });
    return () => sub.remove();
  }, [hasMe]);

  const value = useMemo<Auth>(() => ({
    me,
    ready,
    role,
    chooseRole,
    setup,
    setSetup,
    refresh: async () => setMe(await api<Me>('/auth/me')),
    signIn: async (login, as) => {
      await saveTokens(login);
      if (as) await chooseRole(as);
      else if (!getRole()) await chooseRole('client');
      track('login_success', { is_new: login.is_new });
      // Bosqich "me" dan oldin qo'yiladi: navigator kirish ekranidan to'g'ri joyga yo'naltiradi
      // Mijoz profili (ism, jins, parol) faqat mijoz rejimida; xodim hisobini rahbar to'ldiradi
      if (getRole() !== 'staff' && (login.is_new || !login.user.full_name?.trim())) setSetup('profile');
      else if (!bioAsked() && (await bioKind())) setSetup('biometric');
      await load();
    },
    signOut: async () => {
      await unregisterPush();
      const refresh_token = await getRefreshToken();
      if (refresh_token) await api('/auth/logout', { method: 'POST', body: { refresh_token } }).catch(() => {});
      await clearTokens();
      resetStaffNotices();
      await chooseRole(null);              // keyingi ochilishda yana "Men mijozman / Men xodimman"
      setSetup(null);
      setMe(null);
    },
  }), [me, ready, role, chooseRole, setup, load]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
