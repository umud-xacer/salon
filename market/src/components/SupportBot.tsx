// Yordam boti (TZ 2026-12-16): chetdagi ixcham suzuvchi tugma + ochiladigan chat oynasi.
// Keng tarqalgan muammolar va tayyor yechimlar; ro'yxatda yo'q bo'lsa — foydalanuvchi o'zi yozadi (murojaat).
// Murojaat Super Admin paneli va Telegram botiga tushadi; javob ("tuzatildi"/"qaytadan tekshiring") shu yerda ko'rinadi.
// Kirmagan mehmon: murojaat kaliti brauzerda (localStorage) — faqat o'z murojaatlarini ko'radi.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bot, CheckCircle2, ChevronRight, MessageSquarePlus, Send, ThumbsDown, ThumbsUp, UserRound, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";

import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import { t } from "../i18n";
import { btn, Spinner } from "./ui";

type Cat = "map" | "password" | "signup" | "push" | "booking" | "account" | "payment" | "feature" | "other";
type Ticket = { id: number; category: Cat; message: string; status: "new" | "investigating" | "fixed" | "invalid" | "closed";
  admin_note: string | null; created_at: string; resolved_at: string | null };
type View = { k: "home" } | { k: "topics" } | { k: "bye" } | { k: "topic"; i: number } | { k: "form"; cat: Cat } | { k: "sent" } | { k: "list" };

const KEYS = "chronix.support.keys";
const SEEN = "chronix.support.seen";
const INTRO = "chronix.support.intro";                         // bir marta ko'rsatildi / foydalanuvchi o'zi ochdi-yopdi
const INTRO_SHOW_MS = 2800;

/** Aylana robot ikonka (tugma, sarlavha va xabarlar yonida bir xil) */
export function RobotBadge({ size = 56, ring = true }: { size?: number; ring?: boolean }) {
  return (
    <span aria-hidden style={{ width: size, height: size }}
      className={`relative inline-flex shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-brand to-navy text-white ${ring ? "ring-4 ring-white/80" : ""}`}>
      <Bot size={Math.round(size * 0.5)} strokeWidth={2.1} />
      <span className="absolute -right-0.5 bottom-0.5 h-[22%] w-[22%] rounded-full border-2 border-white bg-emerald-400" />
    </span>
  );
}
const readList = (k: string): string[] => { try { return JSON.parse(localStorage.getItem(k) || "[]"); } catch { return []; } };

// Keng tarqalgan muammolar: aniq, amaliy qadamlar (sayt + ilova uchun bir xil mazmun)
const TOPICS: { cat: Cat; title: string; steps: string[] }[] = [
  { cat: "map", title: "Xaritada joyim ko'rinmayapti", steps: [
    "Xaritaning pastki o'ng burchagidagi «Mening joyim» tugmasini bosing.",
    "Brauzer so'raganda «Ruxsat berish»ni tanlang. Oldin rad etgan bo'lsangiz — manzil satridagi qulf belgisi → Joylashuv → Ruxsat.",
    "Telefonda joylashuv (GPS) yoqilganini tekshiring.",
    "Ko'k nuqta — siz turgan joy. Atrofdagi salonlar shu joyga qarab saralanadi." ] },
  { cat: "password", title: "Parol qabul qilinmayapti", steps: [
    "Parol kamida 8 belgidan iborat bo'lsin.",
    "Unda ingliz harflari (A-Z, a-z) va raqamlar (0-9) aralash bo'lsin — faqat harf yoki faqat raqam bo'lmaydi.",
    "Kirill yoki o'zbek kirill harflari (ж, ў, ғ...) ishlatilmaydi. Klaviatura tilini tekshiring.",
    "Parolni unutgan bo'lsangiz — ilovadagi «Parolni unutdim» orqali Telegram kodi bilan tiklang." ] },
  { cat: "signup", title: "Muassasani ro'yxatdan o'tkazishda xato", steps: [
    "Telefon raqamni Telegram orqali tasdiqlang — tasdiq tugagach keyingi qadam ochiladi.",
    "Parol qoidasi: 8+ belgi, ingliz harflari va raqam aralash.",
    "Manzilni «Joriy manzilni aniqlash» bilan yoki qo'lda to'ldiring, viloyatni ro'yxatdan tanlang.",
    "Ariza yuborilgach Super Admin tasdiqlaydi — shundan so'ng 5 kunlik sinov boshlanadi." ] },
  { cat: "push", title: "Bildirishnomalar kelmayapti", steps: [
    "Ilovani eng so'nggi versiyaga yangilang va bir marta qayta oching.",
    "Telefon sozlamalari → Ilovalar → Chronix → Bildirishnomalar — yoqilgan bo'lsin.",
    "Batareyani tejash rejimida Chronix'ni istisnolarga qo'shing (aks holda Android fonda xabarni ushlab qoladi).",
    "Ilovada hisobingizga kirgan bo'lishingiz kerak — xabarlar hisobga bog'lanadi." ] },
  { cat: "booking", title: "Bron qilish yoki bekor qilish", steps: [
    "Salon sahifasida xizmat, usta va bo'sh vaqtni tanlang, so'ng «Bron qilish»ni bosing.",
    "Bronlaringiz «Bronlarim» bo'limida. Bekor qilish yoki vaqtni ko'chirish ham shu yerda.",
    "Boshlanishiga 10 daqiqadan kam qolgan bronni bekor qilib bo'lmaydi — salonga qo'ng'iroq qiling.",
    "Bo'sh vaqt ko'rinmasa — boshqa kun yoki boshqa ustani tanlab ko'ring." ] },
  { cat: "account", title: "Kira olmayapman / kod kelmayapti", steps: [
    "Telefon raqamni +998 bilan to'liq kiriting.",
    "Tasdiqlash kodi Telegram orqali keladi — Telegram'da Chronix botini oching.",
    "Bir necha marta noto'g'ri urinishdan so'ng hisob qisqa vaqtga bloklanadi — 15 daqiqa kutib qayta urining.",
    "Google yoki Telegram bilan kirish tugmalaridan ham foydalanishingiz mumkin." ] },
];

const CATS: [Cat, string][] = [["map", "Xarita / joylashuv"], ["password", "Parol"], ["signup", "Ro'yxatdan o'tish"],
  ["push", "Bildirishnomalar"], ["booking", "Bron"], ["account", "Hisob / kirish"], ["payment", "To'lov"],
  ["feature", "Yangi funksiya taklifi"], ["other", "Boshqa"]];

const STATUS: Record<Ticket["status"], [string, string]> = {
  new: ["Qabul qilindi", "bg-brand-soft text-brand"],
  investigating: ["O'rganilmoqda", "bg-amber-50 text-amber-700"],
  fixed: ["Tuzatildi", "bg-emerald-50 text-emerald-700"],
  invalid: ["Qayta tekshiring", "bg-slate-100 text-slate-700"],
  closed: ["Yopilgan", "bg-slate-100 text-slate-600"],
};

function reply(s: Ticket["status"]): string | null {
  if (s === "fixed") return t("Siz xabar bergan muammo tuzatildi. Noqulaylik uchun uzr so'raymiz!");
  if (s === "invalid") return t("Muammo topilmadi. Iltimos, qaytadan tekshirib ko'ring.");
  return null;
}

export function SupportBot() {
  const { me } = useAuth();
  const { pathname } = useLocation();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  // Birinchi tashrifda: oyna 2-3 soniya ko'rinadi va silliq yopiladi (telefonda — kichik salomlashuv kartasi).
  // Foydalanuvchi o'zi ochsa/yopsa yoki murojaat qilsa — qaytib majburan ochilmaydi (INTRO belgisi).
  const [intro, setIntro] = useState<"off" | "in" | "out">("off");
  const introHold = useRef(false);
  const [view, setView] = useState<View>({ k: "home" });
  const [helped, setHelped] = useState<number | null>(null);
  const panel = useRef<HTMLDivElement>(null);

  const keys = readList(KEYS);
  const tickets = useQuery<Ticket[]>({
    queryKey: ["support", me?.user.id ?? "guest", keys.length],
    queryFn: () => me ? api<Ticket[]>("/support/tickets")
      : keys.length ? fetch(`/api/v1/support/guest-tickets`, { headers: { "X-Support-Keys": keys.join(",") } }).then((r) => r.ok ? r.json() : [])
      : Promise.resolve([] as Ticket[]),
    staleTime: 60_000,
  });
  const seen = readList(SEEN);
  const answered = (tickets.data ?? []).filter((x) => (x.status === "fixed" || x.status === "invalid") && !seen.includes(`${x.id}:${x.status}`));

  const markIntro = () => { try { localStorage.setItem(INTRO, "1"); } catch { /* jim */ } };
  useEffect(() => {
    if (localStorage.getItem(INTRO) || pathname.endsWith("/bron")) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const t1 = setTimeout(() => { markIntro(); setIntro("in"); }, 1200);
    const t2 = setTimeout(() => { if (!introHold.current) setIntro("out"); }, 1200 + INTRO_SHOW_MS);
    const t3 = setTimeout(() => { if (!introHold.current) setIntro("off"); }, 1200 + INTRO_SHOW_MS + (reduced ? 0 : 450));
    return () => { clearTimeout(t1); clearTimeout(t2); clearTimeout(t3); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("keydown", esc);
    panel.current?.focus();
    return () => document.removeEventListener("keydown", esc);
  }, [open]);
  useEffect(() => {                                             // javoblar ko'rildi — nuqta o'chadi
    if (open && view.k === "list" && answered.length)
      localStorage.setItem(SEEN, JSON.stringify([...seen, ...answered.map((x) => `${x.id}:${x.status}`)].slice(-100)));
  }, [open, view.k, answered.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // Bron sahifasi — o'zining pastki tugmalari bor: u yerda bot ko'rsatilmaydi
  if (pathname.endsWith("/bron")) return null;

  const go = (v: View) => { setView(v); setHelped(null); };
  const openFull = (v: View = answered.length ? { k: "list" } : { k: "home" }) => {
    markIntro(); introHold.current = true; setIntro("off"); setOpen(true); go(v);
  };
  const close = () => { markIntro(); setOpen(false); };

  return (
    <>
      {!open && (
        <div className="fixed bottom-[max(1.25rem,env(safe-area-inset-bottom))] right-4 z-[800] max-lg:bottom-[max(5.5rem,calc(env(safe-area-inset-bottom)+4.5rem))] sm:right-6">
          {intro !== "off" && (
            <div role="status" onMouseEnter={() => { introHold.current = true; }} onMouseLeave={() => { introHold.current = false; setIntro("out"); setTimeout(() => setIntro("off"), 450); }}
              className={`absolute bottom-[calc(100%+12px)] right-0 origin-bottom-right transition-all duration-[450ms] ease-out motion-reduce:transition-none ${intro === "in" ? "chx-intro-in" : "pointer-events-none translate-y-3 scale-90 opacity-0"}`}>
              {/* Kompyuter: oyna ko'rinishi; telefon: ixcham salomlashuv — ekranni to'smaydi */}
              <div className="w-[min(320px,calc(100vw-2rem))] overflow-hidden rounded-3xl bg-white shadow-2xl ring-1 ring-line sm:w-[360px]">
                <div className="flex items-center gap-3 bg-navy px-4 py-3 text-white">
                  <RobotBadge size={36} ring={false} />
                  <span className="min-w-0 flex-1"><b className="block text-[15px]">{t("Chronix yordam")}</b>
                    <span className="block text-xs text-white/70">{t("Onlayn · javob beraman")}</span></span>
                  <button onClick={() => { markIntro(); introHold.current = true; setIntro("off"); }} aria-label={t("Yopish")}
                    className="flex h-8 w-8 items-center justify-center rounded-full hover:bg-white/10"><X size={16} /></button>
                </div>
                <div className="space-y-3 p-4">
                  <Bubble>{t("Salom! Men Chronix yordamchisiman. Loyihamizda biror muammoga duch keldingizmi?")}</Bubble>
                  <YesNo onYes={() => openFull({ k: "topics" })} onNo={() => openFull({ k: "bye" })} />
                </div>
              </div>
            </div>
          )}
          <button onClick={() => openFull()} aria-label={t("Yordam")} title={t("Yordam")}
            className="relative block rounded-full shadow-[0_12px_30px_-10px_rgba(10,22,80,.65)] transition hover:scale-105 active:scale-95">
            <RobotBadge />
            {answered.length > 0 && <span className="absolute right-0.5 top-0.5 h-3.5 w-3.5 rounded-full border-2 border-white bg-hot" />}
          </button>
        </div>
      )}
      {open && (
        <div className="fixed inset-0 z-[950] sm:inset-auto sm:bottom-6 sm:right-6" role="dialog" aria-modal="true" aria-label={t("Chronix yordam")}>
          <button aria-hidden tabIndex={-1} onClick={close} className="absolute inset-0 bg-ink/30 sm:hidden" />
          <div ref={panel} tabIndex={-1}
            className="sheet absolute inset-x-0 bottom-0 flex max-h-[85svh] flex-col overflow-hidden rounded-t-3xl bg-white shadow-2xl outline-none sm:static sm:h-[min(620px,calc(100svh-3rem))] sm:max-h-none sm:w-[380px] sm:rounded-3xl sm:ring-1 sm:ring-line">
            <header className="relative flex items-center gap-3 bg-navy px-4 py-3.5 text-white">
              {view.k !== "home" && (
                <button onClick={() => go(view.k === "topic" ? { k: "topics" } : { k: "home" })} aria-label={t("Orqaga")} className="flex h-9 w-9 items-center justify-center rounded-full hover:bg-white/10"><ArrowLeft size={18} /></button>
              )}
              <RobotBadge size={38} ring={false} />
              <span className="min-w-0 flex-1">
                <b className="block text-[15px] leading-tight">{t("Chronix yordam")}</b>
                <span className="block text-xs text-white/70">{t("Muammoni tanlang yoki o'zingiz yozing")}</span>
              </span>
              <button onClick={close} aria-label={t("Yopish")} className="flex h-9 w-9 items-center justify-center rounded-full hover:bg-white/10"><X size={18} /></button>
              <span aria-hidden className="pointer-events-none absolute inset-x-0 -bottom-px h-2 bg-[radial-gradient(circle_at_8px_0,#fff_5px,transparent_6px)] bg-[length:16px_8px] opacity-90" />
            </header>

            <div className="flex-1 overflow-y-auto overscroll-contain p-4">
              {view.k === "home" && (
                <div className="space-y-4">
                  <Bubble>{t("Salom! Men Chronix yordamchisiman. Loyihamizda biror muammoga duch keldingizmi?")}</Bubble>
                  <YesNo onYes={() => go({ k: "topics" })} onNo={() => go({ k: "bye" })} />
                  {(tickets.data?.length ?? 0) > 0 && (
                    <button onClick={() => go({ k: "list" })} className={`${btn.soft} w-full`}>
                      {t("Murojaatlarim")} ({tickets.data!.length}){answered.length > 0 && <span className="h-2 w-2 rounded-full bg-hot" />}
                    </button>
                  )}
                </div>
              )}

              {view.k === "bye" && (
                <div className="space-y-4">
                  <Bubble mine>{t("Yo'q")}</Bubble>
                  <Bubble>{t("Juda yaxshi! 😊 Chronix bilan vaqtingiz xush o'tsin. Agar keyinroq biror savol yoki muammo chiqsa — pastki burchakdagi robotni bosing, men doim shu yerdaman.")}</Bubble>
                  <button onClick={() => go({ k: "topics" })} className={`${btn.soft} w-full`}><MessageSquarePlus size={18} /> {t("Baribir murojaat qilmoqchiman")}</button>
                  <button onClick={close} className={`${btn.primary} w-full`}>{t("Oynani yopish")}</button>
                </div>
              )}

              {view.k === "topics" && (
                <div className="space-y-4">
                  <Bubble mine>{t("Ha")}</Bubble>
                  <Bubble>{t("Tushunarli. Quyidagi keng tarqalgan muammolardan birini tanlang — yechimini darhol ko'rsataman.")}</Bubble>
                  <ul className="space-y-2">
                    {TOPICS.map((x, i) => (
                      <li key={x.cat}>
                        <button onClick={() => go({ k: "topic", i })} className="flex w-full items-center justify-between gap-3 rounded-2xl border border-line px-4 py-3 text-left text-[14px] font-semibold transition hover:border-brand hover:bg-brand-soft/40">
                          {t(x.title)} <ChevronRight size={16} className="shrink-0 text-muted" />
                        </button>
                      </li>
                    ))}
                  </ul>
                  <button onClick={() => go({ k: "form", cat: "other" })} className={`${btn.primary} w-full`}><MessageSquarePlus size={18} /> {t("Boshqa muammo — o'zim yozaman")}</button>
                </div>
              )}

              {view.k === "topic" && (() => {
                const x = TOPICS[view.i];
                return (
                  <div className="space-y-4">
                    <Bubble mine>{t(x.title)}</Bubble>
                    <Bubble>
                      <ol className="list-decimal space-y-2 pl-4">{x.steps.map((s) => <li key={s}>{t(s)}</li>)}</ol>
                    </Bubble>
                    {helped === null && (
                      <div>
                        <p className="mb-2 text-center text-sm font-semibold text-muted">{t("Yordam berdimi?")}</p>
                        <div className="grid grid-cols-2 gap-2">
                          <button onClick={() => setHelped(1)} className={btn.soft}><ThumbsUp size={16} /> {t("Ha, hal bo'ldi")}</button>
                          <button onClick={() => go({ k: "form", cat: x.cat })} className={btn.soft}><ThumbsDown size={16} /> {t("Yo'q, yozaman")}</button>
                        </div>
                      </div>
                    )}
                    {helped === 1 && <Bubble>{t("Ajoyib! Yana savol bo'lsa — shu yerdaman.")}</Bubble>}
                  </div>
                );
              })()}

              {view.k === "form" && <TicketForm cat={view.cat} me={me ? { name: me.user.full_name, phone: me.user.phone } : null} screen={pathname}
                onSent={(key) => {
                  if (key) localStorage.setItem(KEYS, JSON.stringify([key, ...readList(KEYS)].slice(0, 20)));
                  void qc.invalidateQueries({ queryKey: ["support"] });
                  go({ k: "sent" });
                }} />}

              {view.k === "sent" && (
                <div className="space-y-4 py-6 text-center">
                  <CheckCircle2 size={48} className="mx-auto text-emerald-500" />
                  <p className="text-lg font-extrabold">{t("Murojaatingiz qabul qilindi")}</p>
                  <p className="text-sm text-muted">{t("Jamoamiz ko'rib chiqadi. Javob «Murojaatlarim» bo'limida ko'rinadi.")}</p>
                  <button onClick={() => go({ k: "list" })} className={`${btn.outline} w-full`}>{t("Murojaatlarim")}</button>
                </div>
              )}

              {view.k === "list" && (
                <div className="space-y-3">
                  {tickets.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
                  {!tickets.isLoading && !(tickets.data?.length) && <p className="py-8 text-center text-sm text-muted">{t("Hali murojaat yo'q")}</p>}
                  {(tickets.data ?? []).map((x) => (
                    <article key={x.id} className="rounded-2xl border border-line p-3.5">
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-muted">#{x.id} · {new Date(x.created_at).toLocaleDateString()}</span>
                        <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${STATUS[x.status][1]}`}>{t(STATUS[x.status][0])}</span>
                      </div>
                      <p className="line-clamp-3 text-sm">{x.message}</p>
                      {reply(x.status) && (
                        <p className="mt-2 rounded-xl bg-soft px-3 py-2 text-sm">{reply(x.status)}{x.admin_note ? <><br /><span className="text-muted">{x.admin_note}</span></> : null}</p>
                      )}
                    </article>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function YesNo({ onYes, onNo }: { onYes: () => void; onNo: () => void }) {
  return (
    <div className="grid grid-cols-2 gap-2">
      <button onClick={onYes} className={`${btn.primary} w-full`}>{t("Ha")}</button>
      <button onClick={onNo} className={`${btn.soft} w-full`}>{t("Yo'q")}</button>
    </div>
  );
}

function Bubble({ children, mine }: { children: React.ReactNode; mine?: boolean }) {
  return (
    <div className={`max-w-[92%] rounded-2xl px-4 py-3 text-[14px] leading-relaxed ${mine ? "ml-auto w-fit rounded-br-md bg-brand text-white" : "rounded-bl-md bg-soft text-ink"}`}>
      {children}
    </div>
  );
}

type Whose = "mine" | "other" | "me_person";

function TicketForm({ cat, me, screen, onSent }: { cat: Cat; me: { name: string; phone: string } | null; screen: string; onSent: (key: string | null) => void }) {
  const guest = !me;
  const [category, setCategory] = useState<Cat>(cat);
  const [message, setMessage] = useState("");
  const [whose, setWhose] = useState<Whose>("mine");
  const [about, setAbout] = useState("+998");
  const [contact, setContact] = useState(me?.phone ?? "+998");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const field = "mt-1 w-full rounded-2xl border border-line bg-white px-3.5 py-2.5 text-[16px] outline-none focus:border-brand sm:text-[14px]";
  // Telefon so'raladi: kirmagan bo'lsa yoki muammo akkauntda emas — foydalanuvchining o'zida (bog'lanib aniqlashtiramiz)
  const askPhone = guest || whose === "me_person";
  const digits = (v: string) => v.replace(/\D/g, "").length;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (message.trim().length < 5) return setErr(t("Muammoni qisqacha yozing (kamida 5 belgi)"));
    if (askPhone && digits(contact) < 9) return setErr(t("Javob berishimiz uchun telefon raqamingizni yozing"));
    if (!guest && whose === "other" && digits(about) < 9) return setErr(t("Muammo bo'lgan akkaunt telefon raqamini yozing"));
    setBusy(true); setErr(null);
    const body = { platform: "web", category, screen: screen.slice(0, 80), device: navigator.userAgent.slice(0, 120),
      message: message.trim(), contact: askPhone ? contact.trim() : null,
      about_phone: !guest && whose === "other" ? about.trim() : null };
    try {
      const r = await api<{ id: number; key: string | null }>(guest ? "/support/guest-tickets" : "/support/tickets", { method: "POST", body });
      onSent(r.key);
    } catch (e2) {
      setErr(e2 instanceof ApiError && e2.status === 429 ? t("Juda ko'p murojaat yuborildi. Birozdan so'ng urinib ko'ring.")
        : e2 instanceof ApiError ? t(e2.message) : t("Yuborib bo'lmadi. Internetni tekshiring."));
    } finally { setBusy(false); }
  };

  const WHOSE: [Whose, string][] = [["mine", "Mening akkauntimda"], ["other", "Boshqa akkauntda"], ["me_person", "Akkauntda emas — savol yoki qurilmamda"]];
  return (
    <form onSubmit={submit} className="space-y-3">
      <Bubble>{t("Muammoni qisqa va aniq yozing: qaysi bo'limda, nima qildingiz va nima bo'ldi (xato matni bo'lsa — shuni ham).")}</Bubble>
      {me ? (
        <div className="flex items-center gap-3 rounded-2xl bg-brand-soft/60 px-3.5 py-2.5 text-sm">
          <UserRound size={18} className="shrink-0 text-brand" />
          <span className="min-w-0"><span className="block text-xs text-muted">{t("Murojaat shu akkauntga biriktiriladi")}</span>
            <b className="block truncate">{me.name || t("Ismsiz")} · {me.phone}</b></span>
        </div>
      ) : (
        <Bubble>{t("Siz tizimga kirmagansiz. Javob berishimiz uchun telefon raqamingizni qoldiring.")}</Bubble>
      )}
      {me && (
        <fieldset className="space-y-1.5">
          <legend className="mb-1 text-sm font-semibold">{t("Muammo qayerda?")}</legend>
          {WHOSE.map(([v, l]) => (
            <label key={v} className={`flex cursor-pointer items-center gap-2.5 rounded-2xl border px-3.5 py-2.5 text-sm ${whose === v ? "border-brand bg-brand-soft/40" : "border-line"}`}>
              <input type="radio" name="whose" className="accent-brand" checked={whose === v} onChange={() => setWhose(v)} /> {t(l)}
            </label>
          ))}
        </fieldset>
      )}
      {me && whose === "other" && (
        <label className="block text-sm font-semibold">{t("Muammo bo'lgan akkaunt telefoni")}
          <input className={field} inputMode="tel" maxLength={20} value={about} onChange={(e) => setAbout(e.target.value)} placeholder="+998" />
        </label>
      )}
      <label className="block text-sm font-semibold">{t("Bo'lim")}
        <select className={field} value={category} onChange={(e) => setCategory(e.target.value as Cat)}>
          {CATS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
        </select>
      </label>
      <label className="block text-sm font-semibold">{t("Muammo")}
        <textarea className={`${field} min-h-[110px] resize-y`} maxLength={2000} value={message} onChange={(e) => setMessage(e.target.value)}
          placeholder={t("Masalan: Qidiruvda xaritani ochsam, joyim ko'rinmayapti. «Mening joyim»ni bossam ham hech narsa bo'lmadi.")} />
      </label>
      {askPhone && (
        <label className="block text-sm font-semibold">{t("Bog'lanish uchun telefon raqamingiz")}
          <input className={field} inputMode="tel" maxLength={20} required value={contact} onChange={(e) => setContact(e.target.value)} placeholder="+998" />
        </label>
      )}
      <p className="text-xs text-muted">{t("Parol yoki karta raqamini yozmang — ular avtomatik yashiriladi.")}</p>
      {err && <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700">{err}</p>}
      <button disabled={busy} className={`${btn.primary} w-full`}><Send size={16} /> {busy ? t("Yuborilmoqda…") : t("Yuborish")}</button>
    </form>
  );
}
