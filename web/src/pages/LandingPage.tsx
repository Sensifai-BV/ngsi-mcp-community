import { ArrowRight, BookOpen, Check, Cloud, LogIn, Minus, PlugZap, Server, Terminal } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { AuthMeResponse } from "../api/client";
import { LocaleSwitcher } from "../components/BrokerComponents";
import { FlowCanvas } from "../components/landing/FlowCanvas";
import { cx, GithubMark, Reveal, wrap } from "../components/landing/parts";
import { BrandMark, BUTTON_PRIMARY, BUTTON_SECONDARY, SurfaceCard } from "../components/ui/Surface";
import { COMMUNITY_DOCS_URL, COMMUNITY_ISSUES_URL, COMMUNITY_REPO_URL, SENSIFAI_CONTACT_URL } from "../lib/links";
import { ThemeToggle } from "../theme/ThemeProvider";
import { CodeBlock } from "./HowItWorks/CodeBlock";

// Edition comparison rows: [i18n key, community, business]. A string is shown as-is.
const COMPARISON: readonly (readonly [string, boolean | string, boolean | string])[] = [
  ["editions.rowReadTools", true, true],
  ["editions.rowTemporal", true, true],
  ["editions.rowWrites", true, true],
  ["editions.rowBrokers", true, true],
  ["editions.rowSecurity", true, true],
  ["editions.rowScale", "1 · 3 · 5", "editions.unlimited"],
  ["editions.rowRetention", "editions.retentionCommunity", "editions.retentionBusiness"],
  ["editions.rowApprovals", false, true],
  ["editions.rowFederation", false, true],
  ["editions.rowActuation", false, true],
  ["editions.rowAbac", false, true],
  ["editions.rowAudit", false, true],
  ["editions.rowPolicy", false, true],
  ["editions.rowSupport", "editions.supportCommunity", "editions.supportBusiness"],
];

const BROKERS = ["Orion-LD", "Scorpio", "Stellio", "Orion NGSI-v2", "QuantumLeap", "IoT Agents"];
const AI_HOSTS = ["Claude", "ChatGPT", "Gemini", "Ollama", "VS Code", "Cursor"];

const QUICKSTART_CODE = `git clone ${COMMUNITY_REPO_URL}.git
cd ngsi-mcp-community
cp .env.example .env    # set OIDC, database and MCP_* values
docker compose -f deploy/compose/docker-compose.yml up -d`;

const QUICKSTART_STEPS = [
  { key: "1", icon: Terminal },
  { key: "2", icon: Server },
  { key: "3", icon: PlugZap },
] as const;

const HERO_CTA =
  "inline-flex h-11 items-center justify-center gap-2 rounded-full px-5 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white";

const BUSINESS_TILE =
  "group flex items-start gap-3 rounded-xl border border-white/15 bg-white/5 p-4 transition hover:border-white/30 hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white";

export function LandingPage({
  auth,
  onLocaleSync,
}: {
  readonly auth: AuthMeResponse;
  readonly onLocaleSync: (locale: string) => Promise<void>;
}) {
  const { t } = useTranslation();

  // Hero depth: --leave goes 0 → 1 while the hero scrolls away.
  const hero = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = hero.current;
    if (!el) return;
    let raf = 0;
    const update = () => {
      raf = 0;
      const r = el.getBoundingClientRect();
      el.style.setProperty("--leave", Math.min(1, Math.max(0, -r.top / r.height)).toFixed(4));
    };
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(update);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  const renderCell = (value: boolean | string) => {
    if (value === true) return <Check className="mx-auto size-4 text-brand" aria-label={t("editions.included")} />;
    if (value === false) return <Minus className="mx-auto size-4 text-muted-foreground" aria-label={t("editions.notIncluded")} />;
    return <span className="text-xs font-medium text-foreground">{value.startsWith("editions.") ? t(value) : value}</span>;
  };

  return (
    <div className="min-h-screen overflow-x-clip bg-background text-foreground">
      <a
        href="#landing-main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:border focus:border-border focus:bg-card focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-foreground"
      >
        {t("app.skipToContent")}
      </a>

      {/* Dark glass navigation: it sits over the dark hero and flow scenes in both themes. */}
      <header className="dark sticky top-0 z-30 border-b border-white/10 bg-[#0b0b0f]/75 text-white backdrop-blur-md">
        <div className={cx(wrap, "flex h-16 items-center justify-between gap-2 sm:gap-4")}>
          <div className="flex min-w-0 items-center gap-4 sm:gap-7">
            <a href="#hero" className="flex min-w-0 items-center gap-2">
              <BrandMark />
              <span className="truncate text-xs font-semibold tracking-tight sm:text-sm">{t("app.title")}</span>
            </a>
            <nav aria-label={t("landing.navLabel")} className="hidden items-center gap-5 text-xs font-medium text-white/70 md:flex">
              <a href="#flow" className="transition-colors hover:text-white">
                {t("landing.flowNav")}
              </a>
              <a href="#quickstart" className="transition-colors hover:text-white">
                {t("landing.quickstartNav")}
              </a>
              <a href="#editions" className="transition-colors hover:text-white">
                {t("landing.editionsNav")}
              </a>
              <Link to="/how-it-works" className="transition-colors hover:text-white">
                {t("landing.howItWorksNav")}
              </Link>
            </nav>
          </div>
          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            <a
              href={COMMUNITY_REPO_URL}
              target="_blank"
              rel="noreferrer"
              aria-label={t("landing.githubLabel")}
              title={t("landing.githubLabel")}
              className="hidden size-8 place-items-center rounded-lg text-white/75 transition-colors hover:bg-white/10 hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white sm:grid"
            >
              <GithubMark className="size-4" />
            </a>
            <LocaleSwitcher onLocaleSync={onLocaleSync} />
            <ThemeToggle />
            {auth.authenticated ? (
              <Link to="/" className={`${BUTTON_PRIMARY} h-8 px-2.5 py-0 sm:px-3`}>
                {t("nav.overview")}
              </Link>
            ) : (
              auth.login_url && (
                <a href={auth.login_url} className={`${BUTTON_PRIMARY} h-8 px-2.5 py-0 sm:px-3`}>
                  {t("landing.consoleCta")}
                </a>
              )
            )}
          </div>
        </div>
      </header>

      <main id="landing-main">
        {/* Hero: one dominant image, one headline, source-available calls to action. */}
        <section
          ref={hero}
          id="hero"
          className="relative isolate -mt-16 flex min-h-[94svh] items-end overflow-hidden bg-[#0b0b0f] pt-28 pb-16 text-white sm:pb-24"
        >
          <img
            src="/media/landing/hero-substation.webp"
            alt={t("experience.heroAlt")}
            width={2400}
            height={1340}
            className="hero-media absolute inset-0 -z-10 size-full object-cover"
            fetchPriority="high"
          />
          <div
            className="absolute inset-0 -z-10 bg-[linear-gradient(to_top,rgb(11_11_15/0.95)_0%,rgb(11_11_15/0.65)_40%,rgb(11_11_15/0.2)_72%,rgb(11_11_15/0.45)_100%)]"
            aria-hidden
          />
          <div className={cx(wrap, "grid gap-7")}>
            <Reveal className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/10 px-3 py-1 text-[11px] font-semibold tracking-wide backdrop-blur">
                <span className="size-1.5 rounded-full bg-orange-300" aria-hidden />
                {t("landing.heroBadgeOpenSource")}
              </span>
              <span className="inline-flex items-center rounded-full border border-white/20 bg-white/5 px-3 py-1 text-[11px] font-semibold tracking-wide text-white/90 backdrop-blur">
                {t("landing.heroBadgeCommunity")}
              </span>
            </Reveal>
            <Reveal delay={80}>
              <h1 className="max-w-4xl text-[40px] leading-[1.02] font-semibold tracking-[-0.045em] text-balance sm:text-[64px] lg:text-[80px]">
                {t("landing.heroTitle")}
              </h1>
            </Reveal>
            <Reveal delay={160}>
              <p className="max-w-2xl text-base leading-relaxed text-white/80 sm:text-lg">{t("landing.heroSubtitle")}</p>
            </Reveal>
            <Reveal delay={240} className="flex flex-wrap items-center gap-3">
              <a
                href={COMMUNITY_REPO_URL}
                target="_blank"
                rel="noreferrer"
                className={`${HERO_CTA} bg-white text-[#0b0b0f] hover:bg-white/90`}
              >
                <GithubMark className="size-4" /> {t("editions.communityCta")}
              </a>
              <Link
                to="/how-it-works"
                className={`${HERO_CTA} border border-white/25 bg-white/5 text-white backdrop-blur hover:bg-white/15`}
              >
                <BookOpen className="size-4" aria-hidden /> {t("editions.docsCta")}
              </Link>
              {auth.authenticated ? (
                <Link
                  to="/"
                  className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-sm font-medium text-white/80 underline-offset-4 hover:text-white hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
                >
                  {t("nav.overview")} <ArrowRight className="size-4" aria-hidden />
                </Link>
              ) : (
                auth.login_url && (
                  <a
                    href={auth.login_url}
                    className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-sm font-medium text-white/80 underline-offset-4 hover:text-white hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
                  >
                    <LogIn className="size-4" aria-hidden /> {t("landing.signInCta")}
                  </a>
                )
              )}
            </Reveal>
            <Reveal delay={320} className="mt-4 grid gap-2 border-t border-white/10 pt-5 text-[12px] text-white/70 sm:grid-cols-2">
              <p>
                <span className="mr-2 font-semibold tracking-[0.14em] text-white/85 uppercase">{t("landing.worksWith")}</span>
                {AI_HOSTS.join(" · ")}
              </p>
              <p>
                <span className="mr-2 font-semibold tracking-[0.14em] text-white/85 uppercase">{t("landing.connectsTo")}</span>
                {BROKERS.join(" · ")}
              </p>
            </Reveal>
          </div>
        </section>

        {/* Pinned scroll scene: FIWARE context → Sensifai engine → AI capabilities. */}
        <FlowCanvas />

        {/* Three guarantees */}
        <section className="lp-section border-b border-border">
          <div className={cx(wrap, "grid gap-10 md:grid-cols-3")}>
            {[
              ["01", "landing.storyCh1Title", "landing.storyCh1Body"],
              ["02", "landing.storyCh2Title", "landing.storyCh2Body"],
              ["03", "landing.storyCh3Title", "landing.storyCh3Body"],
            ].map(([n, title, body], i) => (
              <Reveal key={n} delay={i * 90}>
                <div className="font-mono text-xs text-brand">{n}</div>
                <h2 className="mt-3 text-xl font-semibold tracking-tight text-foreground">{t(title ?? "")}</h2>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{t(body ?? "")}</p>
              </Reveal>
            ))}
          </div>
        </section>

        {/* Quick start: self-host the Community edition. */}
        <section id="quickstart" className="lp-section scroll-mt-16 border-b border-border">
          <div className={cx(wrap, "grid gap-12 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:items-start")}>
            <Reveal className="grid gap-4">
              <span className="lp-eyebrow">{t("landing.quickstartEyebrow")}</span>
              <h2 className="lp-title">{t("landing.quickstartTitle")}</h2>
              <p className="lp-lead">{t("landing.quickstartLead")}</p>
              <div className="mt-2 flex flex-wrap gap-3">
                <a href={COMMUNITY_REPO_URL} target="_blank" rel="noreferrer" className={`${BUTTON_PRIMARY} h-10 gap-2 px-5 text-sm`}>
                  <GithubMark className="size-4" /> {t("editions.communityCta")}
                </a>
                <a href={COMMUNITY_DOCS_URL} target="_blank" rel="noreferrer" className={`${BUTTON_SECONDARY} h-10 gap-2 px-5 text-sm`}>
                  <BookOpen className="size-4" aria-hidden /> {t("landing.repoDocsCta")}
                </a>
              </div>
            </Reveal>
            <Reveal delay={90} className="grid min-w-0 gap-5">
              <CodeBlock
                code={QUICKSTART_CODE}
                language="bash"
                label={t("landing.quickstartCodeLabel")}
                copyLabel={t("landing.copy")}
                copiedLabel={t("overview.copied")}
              />
              <ol className="grid gap-3 sm:grid-cols-3">
                {QUICKSTART_STEPS.map(({ key, icon: Icon }) => (
                  <li key={key} className="rounded-xl border border-border bg-card p-4">
                    <div className="flex items-center gap-2">
                      <span className="grid size-7 place-items-center rounded-full bg-[var(--brand-soft)] text-brand">
                        <Icon className="size-3.5" aria-hidden />
                      </span>
                      <span className="font-mono text-[11px] text-muted-foreground">0{key}</span>
                    </div>
                    <h3 className="mt-3 text-sm font-semibold text-foreground">{t(`landing.qsStep${key}Title`)}</h3>
                    <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{t(`landing.qsStep${key}Body`)}</p>
                  </li>
                ))}
              </ol>
            </Reveal>
          </div>
        </section>

        {/* Editions: source-available Community (BSL 1.1) and licensed Business. */}
        <section id="editions" className="lp-section scroll-mt-16 border-b border-border">
          <div className={wrap}>
            <Reveal className="mx-auto grid max-w-3xl justify-items-center gap-4 text-center">
              <span className="lp-eyebrow">{t("editions.eyebrow")}</span>
              <h2 className="lp-title">{t("editions.title")}</h2>
              <p className="lp-lead">{t("editions.lead")}</p>
            </Reveal>

            <div className="mt-14 grid gap-5 lg:grid-cols-2">
              <Reveal>
                <SurfaceCard className="flex h-full flex-col p-7 sm:p-9">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <h3 className="text-2xl font-semibold tracking-tight text-foreground">{t("editions.communityName")}</h3>
                    <span className="rounded-full border border-border bg-muted px-2.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                      {t("editions.communityTag")}
                    </span>
                  </div>
                  <p className="mt-2 text-3xl font-semibold tracking-tight text-foreground">{t("editions.communityPrice")}</p>
                  <p className="mt-1 text-sm text-muted-foreground">{t("editions.communityPriceNote")}</p>
                  <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{t("editions.communitySummary")}</p>
                  <ul className="mt-6 grid gap-2.5 border-t border-border pt-6 text-sm text-foreground">
                    {(["communityF1", "communityF2", "communityF3", "communityF4", "communityF5"] as const).map((k) => (
                      <li key={k} className="flex gap-2.5">
                        <Check className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden />
                        {t(`editions.${k}`)}
                      </li>
                    ))}
                  </ul>
                  <div className="mt-auto flex flex-wrap gap-3 pt-8">
                    <a href={COMMUNITY_REPO_URL} target="_blank" rel="noreferrer" className={`${BUTTON_PRIMARY} h-10 gap-2 px-5 text-sm`}>
                      <GithubMark className="size-4" /> {t("editions.communityCta")}
                    </a>
                    <Link to="/how-it-works" className={`${BUTTON_SECONDARY} h-10 px-5 text-sm`}>
                      {t("editions.docsCta")}
                    </Link>
                  </div>
                </SurfaceCard>
              </Reveal>

              <Reveal delay={90}>
                <div className="dark relative flex h-full flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#0b0b0f] p-7 text-white sm:p-9">
                  <div
                    className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_70%_60%_at_100%_0%,rgb(125_211_252/0.18),transparent_70%),radial-gradient(ellipse_60%_50%_at_0%_100%,rgb(251_146_60/0.16),transparent_70%)]"
                    aria-hidden
                  />
                  <div className="relative flex flex-wrap items-center justify-between gap-3">
                    <h3 className="text-2xl font-semibold tracking-tight">{t("editions.businessName")}</h3>
                    <span className="rounded-full border border-sky-300/40 bg-sky-300/10 px-2.5 py-0.5 text-[11px] font-semibold text-sky-100">
                      {t("editions.businessTag")}
                    </span>
                  </div>
                  <p className="relative mt-2 text-3xl font-semibold tracking-tight">{t("editions.businessPrice")}</p>
                  <p className="relative mt-3 text-sm leading-relaxed text-white/75">{t("editions.businessSummary")}</p>
                  <ul className="relative mt-6 grid gap-2.5 border-t border-white/10 pt-6 text-sm">
                    {(["businessF1", "businessF2", "businessF3", "businessF4", "businessF5"] as const).map((k) => (
                      <li key={k} className="flex gap-2.5">
                        <Check className="mt-0.5 size-4 shrink-0 text-sky-300" aria-hidden />
                        {t(`editions.${k}`)}
                      </li>
                    ))}
                  </ul>
                  <div className="relative mt-8 grid gap-3 sm:grid-cols-2">
                    <a href={SENSIFAI_CONTACT_URL} target="_blank" rel="noreferrer" className={BUSINESS_TILE}>
                      <Cloud className="mt-0.5 size-5 shrink-0 text-sky-300" aria-hidden />
                      <span>
                        <span className="block text-sm font-semibold">{t("editions.hostedTitle")}</span>
                        <span className="mt-0.5 block text-xs text-white/70">{t("editions.hostedBody")}</span>
                      </span>
                    </a>
                    <a href={SENSIFAI_CONTACT_URL} target="_blank" rel="noreferrer" className={BUSINESS_TILE}>
                      <Server className="mt-0.5 size-5 shrink-0 text-orange-300" aria-hidden />
                      <span>
                        <span className="block text-sm font-semibold">{t("editions.selfHostedTitle")}</span>
                        <span className="mt-0.5 block text-xs text-white/70">{t("editions.selfHostedBody")}</span>
                      </span>
                    </a>
                  </div>
                  <div className="relative mt-auto flex flex-wrap items-center gap-x-4 gap-y-2 pt-8">
                    <a
                      href={SENSIFAI_CONTACT_URL}
                      target="_blank"
                      rel="noreferrer"
                      className={`${HERO_CTA} h-10 bg-white text-[#0b0b0f] hover:bg-white/90`}
                    >
                      {t("landing.contactSalesCta")} <ArrowRight className="size-4" aria-hidden />
                    </a>
                    <span className="text-xs text-white/65">{t("editions.businessNote")}</span>
                  </div>
                </div>
              </Reveal>
            </div>

            <Reveal className="mt-10">
              <div className="overflow-x-auto rounded-2xl border border-border bg-card">
                <table className="w-full min-w-[560px] text-left text-sm">
                  <caption className="sr-only">{t("editions.tableCaption")}</caption>
                  <thead>
                    <tr className="border-b border-border text-xs text-muted-foreground">
                      <th scope="col" className="px-5 py-3.5 font-medium">{t("editions.capability")}</th>
                      <th scope="col" className="w-36 px-5 py-3.5 text-center font-semibold text-foreground">{t("editions.communityName")}</th>
                      <th scope="col" className="w-36 px-5 py-3.5 text-center font-semibold text-foreground">{t("editions.businessName")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {COMPARISON.map(([label, community, business]) => (
                      <tr key={label} className="border-b border-border last:border-0">
                        <th scope="row" className="px-5 py-3 font-normal text-foreground">{t(label)}</th>
                        <td className="px-5 py-3 text-center">{renderCell(community)}</td>
                        <td className="px-5 py-3 text-center">{renderCell(business)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Reveal>
          </div>
        </section>

        {/* Bridge to the integration guides */}
        <section className="border-b border-border py-14 sm:py-20">
          <div className={cx(wrap, "flex flex-col items-start justify-between gap-6 md:flex-row md:items-center")}>
            <div className="max-w-2xl">
              <p className="font-mono text-xs tracking-widest text-brand uppercase">{AI_HOSTS.slice(0, 4).join(" · ")}</p>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">{t("canvasFlow.docsBridgeHeading")}</h2>
              <p className="mt-2 text-sm text-muted-foreground">{t("canvasFlow.docsBridgeBody")}</p>
            </div>
            <Link to="/how-it-works" className={`${BUTTON_PRIMARY} h-10 shrink-0 px-5 text-sm`}>
              {t("landing.howItWorksCta")}
            </Link>
          </div>
        </section>

        {/* Closing */}
        <section className="lp-section text-center">
          <Reveal className="mx-auto max-w-2xl px-5 sm:px-8">
            <h2 className="lp-title">{t("experience.closingHeadline")}</h2>
            <p className="lp-lead mt-4">{t("experience.closingBody")}</p>
            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <a href={COMMUNITY_REPO_URL} target="_blank" rel="noreferrer" className={`${BUTTON_PRIMARY} h-10 gap-2 px-5 text-sm`}>
                <GithubMark className="size-4" /> {t("editions.communityCta")}
              </a>
              <a href={SENSIFAI_CONTACT_URL} target="_blank" rel="noreferrer" className={`${BUTTON_SECONDARY} h-10 px-5 text-sm`}>
                {t("landing.contactSalesCta")}
              </a>
            </div>
          </Reveal>
        </section>
      </main>

      <footer className="border-t border-border py-8">
        <div className={cx(wrap, "flex flex-wrap items-center justify-between gap-4 text-xs text-muted-foreground")}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-foreground">{t("app.title")}</span>
            <span>· {t("landing.footerTagline")}</span>
          </div>
          <nav aria-label={t("landing.footerNav")} className="flex flex-wrap items-center gap-4">
            <Link to="/how-it-works" className="hover:text-foreground">
              {t("landing.howItWorksNav")}
            </Link>
            <a href={COMMUNITY_REPO_URL} target="_blank" rel="noreferrer" className="hover:text-foreground">
              GitHub · BSL 1.1
            </a>
            <a href={COMMUNITY_DOCS_URL} target="_blank" rel="noreferrer" className="hover:text-foreground">
              {t("nav.docs")}
            </a>
            <a href={COMMUNITY_ISSUES_URL} target="_blank" rel="noreferrer" className="hover:text-foreground">
              {t("landing.issuesLink")}
            </a>
            <a href={SENSIFAI_CONTACT_URL} target="_blank" rel="noreferrer" className="hover:text-foreground">
              {t("landing.contactLink")}
            </a>
            {!auth.authenticated && auth.login_url && (
              <a href={auth.login_url} className="hover:text-foreground">
                {t("landing.signInCta")}
              </a>
            )}
          </nav>
        </div>
      </footer>
    </div>
  );
}
