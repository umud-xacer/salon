import "./index.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { useEffect } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router-dom";

import { locationPing, normalizePath, track } from "./analytics";

import { AuthProvider } from "./auth";
import { AuthModal } from "./components/AuthModal";
import { Layout } from "./components/Layout";
import Home from "./pages/Home";

// Bosh sahifa asosiy faylda (eng ko'p ochiladi); qolgan sahifalar (Leaflet xaritasi bilan) alohida bo'laklarda —
// bosh sahifa ochilishida yuklanmaydi. Sahifa chizilgach bo'sh paytda oldindan yuklab qo'yiladi (o'tish darhol).
const loadSearch = () => import("./pages/Search");
const loadSalon = () => import("./pages/Salon");
const loadBooking = () => import("./pages/Booking");
const loadBusiness = () => import("./pages/Business");
const loadAccount = () => import("./pages/Account");
const Search = lazy(loadSearch);
const Salon = lazy(loadSalon);
const Booking = lazy(loadBooking);
const Business = lazy(loadBusiness);
const Bookings = lazy(() => loadAccount().then((m) => ({ default: m.Bookings })));
const Profile = lazy(() => loadAccount().then((m) => ({ default: m.Profile })));

function prefetchPages() {
  const run = () => { void loadSearch(); void loadSalon(); void loadBooking(); void loadBusiness(); void loadAccount(); };
  const idle = (window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
  if (idle) idle(run, { timeout: 4000 }); else setTimeout(run, 2500);
}

/** index.html dagi ochilish skeleti (#boot) — React birinchi marta chizgach olib tashlanadi */
function BootDone() {
  useEffect(() => {
    document.getElementById("boot")?.remove();
    if (document.readyState === "complete") prefetchPages();
    else window.addEventListener("load", prefetchPages, { once: true });
  }, []);
  return null;
}

/** Sahifa bo'lagi yuklanayotganda (keyingi o'tishlarda) — header/footer joyida, o'rtada yengil skelet */
function PageLoading() {
  return (
    <div className="mx-auto max-w-7xl animate-pulse px-4 py-10 sm:px-6 lg:px-8" aria-busy="true">
      <div className="h-8 w-2/5 rounded-full bg-soft" />
      <div className="mt-5 h-4 w-3/5 rounded-full bg-soft" />
      <div className="mt-3 h-4 w-1/2 rounded-full bg-soft" />
      <div className="mt-8 h-64 rounded-3xl bg-soft" />
    </div>
  );
}
import { BASE, href, t } from "./i18n";

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false } } });

function NotFound() {
  return (
    <div className="mx-auto max-w-md px-4 py-28 text-center">
      <p className="text-6xl font-extrabold text-brand-grad">404</p>
      <h1 className="mt-3 text-2xl font-extrabold">{t("Sahifa topilmadi")}</h1>
      <a href={href("/")} className="mt-6 inline-flex h-12 items-center rounded-full bg-brand px-6 font-bold text-white">{t("Bosh sahifa")}</a>
    </div>
  );
}

// Analitika: qaysi sahifa ochildi (salon nomi emas — /s/:slug)
function RouteTracker() {
  const { pathname } = useLocation();
  useEffect(() => { track("screen", { path: normalizePath(pathname) }); }, [pathname]);
  useEffect(() => { void locationPing(true); }, []);
  return null;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <BrowserRouter basename={BASE || undefined}>
          <RouteTracker />
          <Suspense fallback={null}>
          <BootDone />
          <Routes>
            {/* Bron — alohida to'liq sahifa (header/footer'siz), lekin kirish oynasi kerak */}
            <Route path="/s/:slug/bron" element={<><Suspense fallback={<PageLoading />}><Booking /></Suspense><AuthModalOnly /></>} />
            <Route path="*" element={
              <Layout>
                <Suspense fallback={<PageLoading />}>
                <Routes>
                  <Route path="/" element={<Home />} />
                  <Route path="/qidiruv" element={<Search />} />
                  <Route path="/biznes" element={<Business />} />
                  <Route path="/s/:slug" element={<Salon />} />
                  <Route path="/bronlarim" element={<Bookings />} />
                  <Route path="/profil" element={<Profile />} />
                  <Route path="*" element={<NotFound />} />
                </Routes>
                </Suspense>
              </Layout>
            } />
          </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);

function AuthModalOnly() { return <AuthModal />; }
