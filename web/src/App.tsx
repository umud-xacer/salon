import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { useAuth } from "./auth/AuthProvider";
import { Spinner } from "./components/ui";
import { BusinessPanel, LegacyPanelRedirect } from "./pages/BusinessPanel";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";
import { ClientOnlyPage, ForcePasswordPage } from "./pages/Notices";

// Xarita kutubxonasi og'ir: faqat Super Admin yuklaydi
const BusinessesPage = lazy(() =>
  import("./modules/superadmin/BusinessesPage").then((m) => ({ default: m.BusinessesPage })),
);
const BusinessTypesPage = lazy(() =>
  import("./modules/superadmin/BusinessTypesPage").then((m) => ({ default: m.BusinessTypesPage })),
);
const AnalyticsPage = lazy(() =>
  import("./modules/superadmin/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage })),
);
const StatsPage = lazy(() =>
  import("./modules/superadmin/StatsPage").then((m) => ({ default: m.StatsPage })),
);
const DirectorsPage = lazy(() =>
  import("./modules/superadmin/DirectorsPage").then((m) => ({ default: m.DirectorsPage })),
);
const AuditPage = lazy(() =>
  import("./modules/superadmin/AuditPage").then((m) => ({ default: m.AuditPage })),
);
const SupportPage = lazy(() =>
  import("./modules/superadmin/SupportPage").then((m) => ({ default: m.SupportPage })),
);
const LoginAlertsPage = lazy(() =>
  import("./modules/superadmin/LoginAlertsPage").then((m) => ({ default: m.LoginAlertsPage })),
);
const PricingPage = lazy(() =>
  import("./modules/superadmin/PricingPage").then((m) => ({ default: m.PricingPage })),
);
const SiteSettingsPage = lazy(() =>
  import("./modules/superadmin/SiteSettingsPage").then((m) => ({ default: m.SiteSettingsPage })),
);
const SubscriptionsPage = lazy(() =>
  import("./modules/superadmin/SubscriptionsPage").then((m) => ({ default: m.SubscriptionsPage })),
);
const SignupsPage = lazy(() =>
  import("./modules/superadmin/SignupsPage").then((m) => ({ default: m.SignupsPage })),
);
const SuperAdminShell = lazy(() =>
  import("./modules/superadmin/SuperAdminShell").then((m) => ({ default: m.SuperAdminShell })),
);

function Home() {
  const { me } = useAuth();
  if (me?.workspace === "superadmin") return <Navigate to="/superadmin" replace />;
  const first = me?.memberships[0];
  return first ? <Navigate to={`/${first.business_slug}`} replace /> : <ClientOnlyPage />;
}

export const SIGNUP_PATH = "/royxatdan-otish";

export function App() {
  const { me, loading } = useAuth();
  const { pathname } = useLocation();

  if (loading) return <Spinner />;
  // Ro'yxatdan o'tish: kirmagan yoki hali muassasasi yo'q (mijoz) foydalanuvchi
  if (pathname === SIGNUP_PATH && (!me || (me.workspace === "client"))) return <SignupPage />;
  if (!me) return <LoginPage />;
  if (me.user.must_change_password) return <ForcePasswordPage />;

  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route
        path="/superadmin/*"
        element={
          me.workspace === "superadmin" ? (
            <Suspense fallback={<Spinner />}>
            <SuperAdminShell>
              <Suspense fallback={<Spinner />}>
                <Routes>
                  <Route index element={<BusinessesPage />} />
                  <Route path="statistika" element={<StatsPage />} />
                  <Route path="arizalar" element={<SignupsPage />} />
                  <Route path="analitika" element={<AnalyticsPage />} />
                  <Route path="direktorlar" element={<DirectorsPage />} />
                  <Route path="foydalanuvchilar" element={<Navigate to="/superadmin/direktorlar" replace />} />
                  <Route path="jurnal" element={<AuditPage />} />
                  <Route path="kirishlar" element={<LoginAlertsPage />} />
                  <Route path="murojaatlar" element={<SupportPage />} />
                  <Route path="turlar" element={<BusinessTypesPage />} />
                  <Route path="narxlar" element={<PricingPage />} />
                  <Route path="obunalar" element={<SubscriptionsPage />} />
                  <Route path="sayt" element={<SiteSettingsPage />} />
                  <Route path="types" element={<Navigate to="/superadmin/turlar" replace />} />
                  <Route path="t/:typeSlug" element={<BusinessesPage />} />
                  <Route path=":typePath" element={<BusinessesPage />} />
                  <Route path="*" element={<Navigate to="/superadmin" replace />} />
                </Routes>
              </Suspense>
            </SuperAdminShell>
            </Suspense>
          ) : (
            <Navigate to="/" replace />
          )
        }
      />
      {/* Eski /b/6/... — muassasa havolasiga: /barber-lab/... */}
      <Route path="/b/:businessId/*" element={<LegacyPanelRedirect />} />
      <Route path="/:businessSlug/*" element={<BusinessPanel />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
