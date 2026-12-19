import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink } from "react-router-dom";

import { apiClient, type AuthMeResponse } from "../api/client";
import { ThemeToggle } from "../theme/ThemeProvider";
import { LocaleSwitcher } from "./BrokerComponents";
import { BrandMark, BUTTON_SECONDARY, SELECT_CLASS } from "./ui/Surface";
import { SENSIFAI_CONTACT_URL } from "../lib/links";

interface NavItem {
  readonly to: string;
  readonly key: string;
  readonly icon: "overview" | "connections" | "tools" | "access" | "team" | "audit" | "usage" | "settings" | "docs";
}

const NAV_GROUPS: ReadonlyArray<{ readonly groupKey: string; readonly items: readonly NavItem[] }> = [
  {
    groupKey: "navGroups.workspace",
    items: [
      { to: "/", key: "nav.overview", icon: "overview" },
      { to: "/connections", key: "nav.connections", icon: "connections" },
      { to: "/tools", key: "nav.tools", icon: "tools" },
    ],
  },
  {
    groupKey: "navGroups.governance",
    items: [
      { to: "/access", key: "nav.access", icon: "access" },
      { to: "/team", key: "nav.team", icon: "team" },
      { to: "/audit", key: "nav.audit", icon: "audit" },
    ],
  },
  {
    groupKey: "navGroups.platform",
    items: [
      { to: "/usage", key: "nav.usage", icon: "usage" },
      { to: "/settings", key: "nav.settings", icon: "settings" },
      { to: "/how-it-works", key: "nav.howItWorks", icon: "docs" },
      { to: "/docs", key: "nav.docs", icon: "docs" },
    ],
  },
];

function NavIcon({ kind }: { readonly kind: NavItem["icon"] }) {
  const common = {
    width: 15,
    height: 15,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.75,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
    className: "shrink-0 opacity-80",
  };
  switch (kind) {
    case "overview":
      return (
        <svg {...common}>
          <rect x="3" y="3" width="7" height="7" rx="1.5" />
          <rect x="14" y="3" width="7" height="7" rx="1.5" />
          <rect x="3" y="14" width="7" height="7" rx="1.5" />
          <rect x="14" y="14" width="7" height="7" rx="1.5" />
        </svg>
      );
    case "connections":
      return (
        <svg {...common}>
          <ellipse cx="12" cy="5" rx="8" ry="3" />
          <path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3" />
          <path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5" />
        </svg>
      );
    case "tools":
      return (
        <svg {...common}>
          <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
        </svg>
      );
    case "access":
      return (
        <svg {...common}>
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
        </svg>
      );
    case "team":
      return (
        <svg {...common}>
          <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
        </svg>
      );
    case "audit":
      return (
        <svg {...common}>
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <path d="M14 2v6h6M16 13H8M16 17H8M10 9H8" />
        </svg>
      );
    case "usage":
      return (
        <svg {...common}>
          <path d="M3 3v18h18" />
          <path d="M7 16l4-4 4 4 5-6" />
        </svg>
      );
    case "settings":
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </svg>
      );
    case "docs":
      return (
        <svg {...common}>
          <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20" />
        </svg>
      );
  }
}

export function AppLayout({
  auth,
  onLogout,
  onLocaleSync,
  onContextChanged,
  children,
}: {
  readonly auth: AuthMeResponse;
  readonly onLogout: () => Promise<void>;
  readonly onLocaleSync: (loc: string) => Promise<void>;
  readonly onContextChanged?: () => Promise<void>;
  readonly children: ReactNode;
}) {
  const { t } = useTranslation();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const orgs = auth.orgs ?? [];
  const activeOrg = orgs.find((o) => o.org_id === auth.active_org_id) ?? orgs[0];
  const workspaces = activeOrg?.workspaces ?? [];

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between px-3 py-4">
      <div className="space-y-5">
        <div className="space-y-2 px-2">
          <div className="flex items-center justify-between gap-2">
            <Link to="/" className="flex min-w-0 items-center gap-2.5">
              <BrandMark />
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold tracking-tight text-foreground">
                  {t("app.title")}
                </div>
                <div className="truncate text-[11px] text-muted-foreground">European Console</div>
              </div>
            </Link>
          </div>
          {auth.plan_tier && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex rounded-full border border-border bg-muted px-2 py-0.5 font-mono text-[10px] font-medium uppercase text-muted-foreground">
                {auth.edition === "community"
                  ? t("editions.communityBadge")
                  : auth.plan_tier.replace(/_/g, " ")}
              </span>
              {auth.edition === "community" && (
                <a
                  href={auth.upgrade_url ?? SENSIFAI_CONTACT_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="text-[10px] font-semibold text-brand underline-offset-2 hover:underline"
                >
                  {t("editions.upgradeLink")}
                </a>
              )}
            </div>
          )}
        </div>

        {orgs.length > 0 && workspaces.length > 0 && (
          <div className="px-1">
            <label htmlFor="header-workspace-switch" className="sr-only">
              {t("team.workspaceLabel")}
            </label>
            <select
              id="header-workspace-switch"
              value={auth.installation_id ?? workspaces[0]?.installation_id}
              onChange={(e) => {
                const wsId = e.target.value;
                const ownerOrg = orgs.find((o) =>
                  o.workspaces.some((w) => w.installation_id === wsId),
                );
                if (ownerOrg) {
                  void apiClient
                    .switchContext(ownerOrg.org_id, wsId)
                    .then(() => onContextChanged?.());
                }
              }}
              className={`${SELECT_CLASS} w-full`}
            >
              {orgs.map((o) =>
                o.workspaces.map((w) => (
                  <option key={w.installation_id} value={w.installation_id}>
                    {o.display_name} / {w.display_name}
                  </option>
                )),
              )}
            </select>
          </div>
        )}

        <nav aria-label="Primary" className="space-y-5">
          {NAV_GROUPS.map((group) => (
            <div key={group.groupKey} className="space-y-1">
              <div className="px-2.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                {t(group.groupKey)}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    onClick={() => setMobileNavOpen(false)}
                    className={({ isActive }) =>
                      `flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors ${
                        isActive
                          ? "border border-border bg-muted text-foreground shadow-2xs"
                          : "border border-transparent text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                      }`
                    }
                  >
                    <NavIcon kind={item.icon} />
                    <span>{t(item.key)}</span>
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
      </div>

      <div className="space-y-3 border-t border-border pt-4">
        <div className="rounded-lg border border-border bg-background/70 px-3 py-2 text-[11px] leading-relaxed text-muted-foreground">
          <div className="flex items-center gap-2 font-medium text-foreground">
            <span
              className={`h-2 w-2 shrink-0 rounded-full ${
                auth.read_only_mode ? "bg-emerald-500" : "bg-amber-500"
              }`}
              aria-hidden="true"
            />
            <span>{auth.read_only_mode ? t("affect.autonomyReadOnly") : t("affect.autonomySupervised")}</span>
          </div>
          <p className="mt-1">
            {auth.read_only_mode ? t("app.readOnlyBanner") : t("app.governedWriteBanner")}
          </p>
        </div>

        <div className="flex items-center justify-between gap-2 px-1">
          <Link
            to="/landing"
            className="text-xs font-medium text-muted-foreground hover:text-foreground"
          >
            {t("landing.storyLink")}
          </Link>
          {auth.authenticated && (
            <button
              type="button"
              onClick={() => void onLogout()}
              className="text-xs font-medium text-muted-foreground hover:text-foreground"
            >
              {t("app.signOutButton")}
            </button>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:border focus:border-border focus:bg-card focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-foreground"
      >
        {t("app.skipToContent")}
      </a>

      <div className="flex min-h-screen">
        {/* Desktop Sidebar */}
        <aside className="hidden w-64 shrink-0 border-r border-border bg-card/70 lg:block">
          <div className="sticky top-0 h-screen overflow-y-auto">{sidebarContent}</div>
        </aside>

        {/* Mobile Drawer */}
        {mobileNavOpen && (
          <div className="fixed inset-0 z-40 flex lg:hidden">
            <div
              className="fixed inset-0 bg-black/50 backdrop-blur-xs"
              onClick={() => setMobileNavOpen(false)}
              aria-hidden="true"
            />
            <aside className="relative z-50 w-68 border-r border-border bg-card">
              {sidebarContent}
            </aside>
          </div>
        )}

        {/* Main Workspace */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-border bg-background/85 px-4 backdrop-blur-md sm:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileNavOpen((prev) => !prev)}
                aria-label={t("nav.menuToggle")}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-card text-foreground hover:bg-muted lg:hidden"
              >
                <svg
                  width="15"
                  height="15"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  aria-hidden="true"
                >
                  <path d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              </button>
              <span className="truncate text-xs font-medium text-muted-foreground lg:hidden">
                {t("app.title")}
              </span>
              <span className="hidden items-center gap-2 rounded-full border border-border bg-card px-2.5 py-1 text-[11px] font-medium text-muted-foreground sm:inline-flex">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    auth.read_only_mode ? "bg-emerald-500" : "bg-amber-500"
                  }`}
                  aria-hidden="true"
                />
                <span className="truncate">{auth.subject ?? auth.installation_id ?? "workspace"}</span>
              </span>
            </div>

            <div className="flex items-center gap-2">
              <LocaleSwitcher onLocaleSync={onLocaleSync} />
              <ThemeToggle />
              {auth.authenticated && (
                <button
                  type="button"
                  onClick={() => void onLogout()}
                  className={`${BUTTON_SECONDARY} hidden h-8 px-3 py-0 sm:inline-flex`}
                >
                  {t("app.signOutButton")}
                </button>
              )}
            </div>
          </header>

          <main id="main-content" className="mx-auto w-full max-w-6xl flex-1 px-4 py-7 sm:px-8">
            {children}
          </main>
        </div>
      </div>
    </div>
  );
}
