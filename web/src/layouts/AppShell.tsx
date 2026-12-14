import { ChevronDown, KeyRound, LogOut, Menu, Pencil, X, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { locationPing, normalizePath, track } from "../analytics";

import { useAuth } from "../auth/AuthProvider";
import { ChangePasswordDialog } from "../components/ChangePasswordDialog";
import { ProfileNameDialog } from "../components/ProfileNameDialog";
import { TelegramLinkBanner, TelegramLinkButton } from "../components/TelegramLinkButton";
import { Logo } from "../components/ui";
import { LangSwitch, t } from "../i18n";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;                 // faqat aynan shu manzilda faol
  sub?: boolean;                 // ichki band (masalan, "Salonlar" ostidagi turlar)
  badge?: number;                // yonidagi son
}

const footerButton = "flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm text-white/80 hover:bg-white/10";

export function AppShell({ nav, title, header, mobileTitle, children }: {
  nav: NavItem[];
  title: string;
  header?: ReactNode;
  mobileTitle?: ReactNode;          // telefondagi yuqori qatorda nom o'rniga (masalan, filial almashtirgich)
  children: ReactNode;
}) {
  const { me, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const [changingPassword, setChangingPassword] = useState(false);
  const [editingName, setEditingName] = useState(false);
  const { pathname } = useLocation();

  // Hududiy analitika: panel faqat IP bo'yicha (joylashuv so'ralmaydi)
  useEffect(() => { void locationPing(false); }, []);

  // Analitika: qaysi bo'lim (kalendar, kassa, mijozlar...) ochildi
  useEffect(() => {
    track("screen", { path: normalizePath(pathname) });
  }, [pathname]);

  // Menyu ekranga sig'masa (telefon, past noutbuk) — pastda yana bo'lim borligi ko'rinib tursin (Obuna, sozlamalar yo'qolmasin)
  const navRef = useRef<HTMLElement>(null);
  const [more, setMore] = useState(false);
  const checkMore = useCallback(() => {
    const el = navRef.current;
    if (el) setMore(el.scrollHeight - el.scrollTop - el.clientHeight > 12);
  }, []);
  useEffect(() => {
    const el = navRef.current;
    if (!el) return;
    checkMore();
    const ro = new ResizeObserver(checkMore);
    ro.observe(el);
    return () => ro.disconnect();
  }, [checkMore, nav.length]);
  // Ochiq bo'lim menyuda ko'rinib tursin (masalan, Obuna ochiq bo'lsa menyu o'sha joydan ochiladi)
  useEffect(() => {
    navRef.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: "nearest" });
  }, [open, pathname]);

  // Telefonda menyu ochiq paytda bron ogohlantirishlari (AttendanceAlerts) uning ustida turmasin — index.css
  useEffect(() => {
    document.documentElement.classList.toggle("menu-open", open);
    return () => document.documentElement.classList.remove("menu-open");
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="min-h-dvh md:flex">
      {/* Telefon va kichik planshetda menyu ustma-ust ochiladi, kontentni surmaydi */}
      {open && <button aria-label={t("Menyuni yopish")} className="fixed inset-0 z-30 bg-navy/60 md:hidden" onClick={() => setOpen(false)} />}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex h-dvh w-72 max-w-[85vw] flex-col bg-navy text-white transition-transform md:sticky md:top-0 md:w-60 md:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center gap-3 px-4 py-3 md:py-4">
          <Logo />
          <span className="min-w-0 flex-1 truncate font-semibold">{title}</span>
          <button className="-m-2 rounded-lg p-2 hover:bg-white/10 md:hidden" onClick={() => setOpen(false)} aria-label={t("Menyuni yopish")}>
            <X size={22} />
          </button>
        </div>
        {header && <div className="px-3 pb-2">{header}</div>}
        <div className="relative flex min-h-0 flex-1 flex-col">
        <nav ref={navRef} onScroll={checkMore} className="min-h-0 flex-1 space-y-0.5 overflow-y-auto overscroll-contain px-3 py-2 md:space-y-1">
          {nav.map(({ to, label, icon: Icon, end, sub, badge }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg py-2.5 text-sm md:py-2 ${sub ? "ml-4 border-l border-white/15 pl-3" : "px-3"} ${
                  isActive ? "bg-primary" : "text-white/80 hover:bg-white/10"}`
              }
            >
              <Icon size={sub ? 16 : 18} aria-hidden />
              <span className="min-w-0 flex-1 truncate">{label}</span>
              {badge !== undefined && <span className="mr-2 text-xs tabular-nums text-white/60">{badge}</span>}
            </NavLink>
          ))}
        </nav>
        {more && (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 flex h-14 items-end justify-center bg-gradient-to-t from-navy to-transparent pb-1.5">
            <button type="button" aria-label={t("Pastdagi bo'limlarni ko'rsatish")}
              onClick={() => navRef.current?.scrollBy({ top: navRef.current.clientHeight * 0.8, behavior: "smooth" })}
              className="pointer-events-auto flex size-8 items-center justify-center rounded-full bg-white text-navy shadow-lg">
              <ChevronDown size={18} aria-hidden />
            </button>
          </div>
        )}
        </div>
        <div className="border-t border-white/10 px-3 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] md:p-3">
          {/* Telefonda ism va Chiqish bitta qatorda, til yuqori qatorda bor — bo'limlarga ko'proq joy qoladi */}
          <div className="flex items-center gap-1 md:block">
          <button onClick={() => { setOpen(false); setEditingName(true); }} title={t("Ismni tahrirlash")}
            className="flex min-w-0 flex-1 items-center gap-2 truncate rounded-lg px-3 py-2 text-left text-sm text-white/70 hover:bg-white/10 md:w-full md:pb-2 md:pt-1">
            <span className="min-w-0 flex-1 truncate">{me?.user.full_name || me?.user.phone}</span>
            <Pencil size={14} aria-hidden className="shrink-0" />
            <span className="sr-only">{t("Ismni tahrirlash")}</span>
          </button>
          <button onClick={() => void signOut()} className="flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-sm text-white/80 hover:bg-white/10 md:hidden">
            <LogOut size={18} aria-hidden />
            {t("Chiqish")}
          </button>
          </div>
          {/* Direktor ham o'zi almashtiradi (sql/091); xodimnikini rahbari beradi */}
          {(me?.workspace === "superadmin" || me?.memberships.some((m) => m.role === "owner")) && (
            <button onClick={() => { setOpen(false); setChangingPassword(true); }} className={footerButton}>
              <KeyRound size={18} aria-hidden />
              {t("Parolni o'zgartirish")}
            </button>
          )}
          {me?.workspace === "business" && <TelegramLinkButton className={footerButton} />}
          <button onClick={() => void signOut()} className={`${footerButton} max-md:hidden`}>
            <LogOut size={18} aria-hidden />
            {t("Chiqish")}
          </button>
          <div className="hidden px-3 pt-2 md:block"><LangSwitch dark /></div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <div className="sticky top-0 z-20 flex items-center gap-3 border-b border-line bg-white px-4 py-3 md:hidden">
          <button className="-m-2 rounded-lg p-2 hover:bg-page" onClick={() => setOpen(true)} aria-label={t("Menyu")} aria-expanded={open}>
            <Menu size={24} />
          </button>
          <Logo size={28} />
          {mobileTitle ? <div className="min-w-0 flex-1">{mobileTitle}</div>
            : <span className="min-w-0 flex-1 truncate font-semibold text-navy">{title}</span>}
          <LangSwitch />
        </div>
        <main className="mx-auto max-w-5xl p-3 sm:p-4 md:p-6">
          {me?.workspace === "business" && <TelegramLinkBanner />}
          {children}
        </main>
      </div>
      {changingPassword && <ChangePasswordDialog onClose={() => setChangingPassword(false)} />}
      {editingName && <ProfileNameDialog onClose={() => setEditingName(false)} />}
    </div>
  );
}
