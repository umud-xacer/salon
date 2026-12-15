import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import { ApiError } from "./api/client";
import { App } from "./App";
import { AuthProvider } from "./auth/AuthProvider";
import { VersionWatch } from "./components/VersionWatch";
import { LangProvider } from "./i18n";
import "./index.css";
import { onReconnect } from "./api/connection";
import { OfflineBanner } from "./components/OfflineBanner";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      // 4xx javobni takrorlash foydasiz: huquq yoki ma'lumot xatosi o'z-o'zidan tuzalmaydi
      // Internet yo'q (status 0) — takrorlanadi; aloqa tiklanganda baribir qayta olinadi (OfflineBanner)
      retry: (count, error) => !(error instanceof ApiError && error.status > 0 && error.status < 500) && count < 2,
    },
  },
});

// Aloqa tiklandi — ochiq sahifadagi ma'lumotlar darhol qayta olinadi (TZ 2026-12-15)
onReconnect(() => { void queryClient.refetchQueries({ type: "active" }); });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <LangProvider>
            <App />
            <VersionWatch />
            <OfflineBanner />
          </LangProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
