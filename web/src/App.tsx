import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { apiClient, type AuthMeResponse } from "./api/client";
import { AppLayout } from "./components/Layout";
import { HowItWorksPage } from "./pages/HowItWorks/HowItWorksPage";
import { LandingPage } from "./pages/LandingPage";
import {
  AccessPage,
  AuditPage,
  ConnectionDetailPage,
  ConnectionsListPage,
  DocsPage,
  NewConnectionPage,
  OverviewPage,
  SettingsPage,
  ToolsPage,
} from "./pages/Pages";
import { InviteAcceptPage, TeamPage, PlanUsagePage } from "./pages/TeamAndBillingPages";
import { ThemeProvider } from "./theme/ThemeProvider";

function AppRoutes() {
  const { t, i18n } = useTranslation();
  const [auth, setAuth] = useState<AuthMeResponse | null>(null);

  const loadSession = useCallback(async () => {
    const me = await apiClient.getAuthMe();
    setAuth(me);
    if (me.locale) {
      await i18n.changeLanguage(me.locale);
      document.documentElement.lang = me.locale;
    }
  }, [i18n]);

  useEffect(() => {
    void loadSession();
  }, [loadSession]);

  if (!auth) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-background text-sm text-muted-foreground">
        {t("app.loading")}
      </main>
    );
  }

  const handleLogout = async () => {
    const res = await apiClient.logout();
    if (res.end_session_url) {
      window.location.href = res.end_session_url;
    } else {
      await loadSession();
    }
  };

  const handleLocaleSync = async (locale: string) => {
    if (auth.authenticated) {
      await apiClient.setLocale(locale);
    }
  };

  if (!auth.authenticated) {
    return (
      <BrowserRouter>
        <Routes>
          <Route
            path="/invite/:token"
            element={
              <main className="min-h-screen bg-background p-6">
                <InviteAcceptPage auth={auth} onAccepted={loadSession} />
              </main>
            }
          />
          <Route
            path="/how-it-works"
            element={<HowItWorksPage auth={auth} onLocaleSync={handleLocaleSync} />}
          />
          <Route
            path="*"
            element={<LandingPage auth={auth} onLocaleSync={handleLocaleSync} />}
          />
        </Routes>
      </BrowserRouter>
    );
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/landing"
          element={<LandingPage auth={auth} onLocaleSync={handleLocaleSync} />}
        />
        <Route
          path="*"
          element={
            <AppLayout
              auth={auth}
              onLogout={handleLogout}
              onLocaleSync={handleLocaleSync}
              onContextChanged={loadSession}
            >
              <Routes>
                <Route path="/" element={<OverviewPage auth={auth} />} />
                <Route path="/connections" element={<ConnectionsListPage />} />
                <Route path="/connections/new" element={<NewConnectionPage />} />
                <Route path="/connections/:id" element={<ConnectionDetailPage />} />
                <Route path="/tools" element={<ToolsPage />} />
                <Route path="/access" element={<AccessPage auth={auth} onPermissionsUpdated={loadSession} />} />
                <Route path="/team" element={<TeamPage auth={auth} onContextChanged={loadSession} />} />
                <Route path="/invite/:token" element={<InviteAcceptPage auth={auth} onAccepted={loadSession} />} />
                <Route path="/usage" element={<PlanUsagePage />} />
                <Route path="/audit" element={<AuditPage />} />
                <Route path="/settings" element={<SettingsPage onLocaleSync={handleLocaleSync} />} />
                <Route
                  path="/how-it-works"
                  element={<HowItWorksPage auth={auth} onLocaleSync={handleLocaleSync} embedded />}
                />
                <Route path="/docs" element={<DocsPage auth={auth} />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </AppLayout>
          }
        />
      </Routes>
    </BrowserRouter>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <AppRoutes />
    </ThemeProvider>
  );
}

export default App;
