import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("full OIDC login, community landing, dark/light theme, Launch UI dashboard & axe a11y audit", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => consoleErrors.push(err.message));

  // Reveal transitions finish instantly under reduced motion, so axe never samples a mid-fade colour.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");

  // Community project page: hero, scroll-driven flow canvas, quick start, editions
  await expect(
    page.getByRole("heading", { name: "Your infrastructure generates data. Your AI needs context." }).first(),
  ).toBeVisible();
  await expect(page.locator("#hero").getByRole("link", { name: "Get the source" })).toBeVisible();
  await expect(page.locator("#hero").getByRole("link", { name: "Read the docs" })).toBeVisible();
  await expect(page.locator('#hero img[src="/media/landing/hero-substation.webp"]')).toBeVisible();
  await expect(page.locator('a[href="https://github.com/Sensifai-BV/ngsi-mcp-community"]').first()).toBeAttached();
  await expect(page.locator("#flow canvas")).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Run it on your own infrastructure." })).toBeAttached();
  await expect(page.getByRole("heading", { name: "Source available at the core. Licensed for commercial use." })).toBeAttached();
  await expect(page.getByRole("link", { name: /Talk to Sensifai/ }).first()).toBeAttached();
  await expect(page.locator('a[href="https://sensifai.com/en/contact"]').first()).toBeAttached();
  await expect(page.getByRole("link", { name: "Explore How It Works" }).first()).toBeAttached();
  // Hosted pricing, the call estimator and the product film are not part of the Community project page.
  await expect(page.locator("#pricing")).toHaveCount(0);
  await expect(page.locator("video")).toHaveCount(0);
  await expect(page.locator('a[href*="marketplace"]')).toHaveCount(0);

  // Audit Landing page in Light mode
  const landingLightAxe = await new AxeBuilder({ page }).analyze();
  expect(landingLightAxe.violations).toEqual([]);

  // Toggle Dark Mode and verify zero axe violations
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  const landingDarkAxe = await new AxeBuilder({ page }).analyze();
  expect(landingDarkAxe.violations).toEqual([]);

  // Verify Landing page responsive layout across 1024px tablet landscape, 768px tablet, and 375px mobile
  for (const vp of [
    { width: 1024, height: 768 },
    { width: 768, height: 1024 },
    { width: 375, height: 812 },
  ]) {
    await page.setViewportSize(vp);
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(hasOverflow).toBe(false);
  }
  await page.setViewportSize({ width: 1440, height: 900 });

  // Verify dedicated /how-it-works page (AI tabs, architecture diagram, Light & Dark a11y + mobile)
  await page.locator("#hero").getByRole("link", { name: "Read the docs" }).click();
  await expect(page.getByRole("heading", { name: "How Sensifai NGSI MCP Works" })).toBeVisible();
  await page.getByRole("tab", { name: "Claude" }).click();
  await expect(page.getByText(/claude_desktop_config\.json/).first()).toBeVisible();
  await page.getByRole("tab", { name: "Gemini" }).click();
  await expect(page.getByText(/settings\.json/).first()).toBeVisible();
  const hiwDarkAxe = await new AxeBuilder({ page }).analyze();
  expect(hiwDarkAxe.violations).toEqual([]);

  await page.getByRole("button", { name: "Switch to light mode" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  const hiwLightAxe = await new AxeBuilder({ page }).analyze();
  expect(hiwLightAxe.violations).toEqual([]);

  await page.setViewportSize({ width: 375, height: 812 });
  const hiwMobileOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(hiwMobileOverflow).toBe(false);
  await page.setViewportSize({ width: 1440, height: 900 });

  // Navigate back to landing for Sign-in test
  await page.goto("/");

  // Click sign-in and complete real OIDC callback flow -> authenticated Launch UI dashboard
  await page.getByRole("banner").getByRole("link", { name: "Console" }).click();
  await expect(page.getByRole("heading", { name: "Deployment & MCP Endpoint Overview" })).toBeVisible();
  await expect(page.getByText("Agent Autonomy Mode")).toBeVisible();

  // Audit Overview page in Light and Dark mode with axe-core
  const overviewLightAxe = await new AxeBuilder({ page }).analyze();
  expect(overviewLightAxe.violations).toEqual([]);
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  const overviewDarkAxe = await new AxeBuilder({ page }).analyze();
  expect(overviewDarkAxe.violations).toEqual([]);

  // Verify Team & Orgs page + invite generation + Workspaces tab + Community plan limits
  await page.getByRole("navigation", { name: "Primary" }).getByRole("link", { name: "Team & Orgs", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Organizations, Workspaces & Team Governance" })).toBeVisible();
  await page.getByLabel("Work Email").fill("engineer@sensifai.eu");
  await page.getByRole("button", { name: "Generate Invite Link" }).click();
  await expect(page.getByText(/\/invite\/cbinv_/)).toBeVisible();
  await page.getByRole("button", { name: "Workspaces", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Create Organization" })).toBeVisible();
  const teamAxe = await new AxeBuilder({ page }).analyze();
  expect(teamAxe.violations).toEqual([]);

  await page.getByRole("link", { name: "Plan & Usage", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Plan & Usage" })).toBeVisible();
  await expect(page.getByText("Community plan limits")).toBeVisible();
  await expect(page.getByText("You are running the Community edition")).toBeVisible();

  // Audit log lists events; Community has no audit export
  await page.getByRole("link", { name: "Audit Log", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Installation Audit Trail" })).toBeVisible();
  await expect(page.locator('a[href*="/audit/export"]')).toHaveCount(0);

  // Add real local Scorpio broker connection & inspect capability matrix
  await page.getByRole("link", { name: "Connections", exact: true }).click();
  await page.getByRole("link", { name: "Connect NGSI-LD Broker" }).click();
  await page.getByLabel("Broker Identifier").fill("scorpio-e2e");
  await page.getByLabel("Display Name").fill("E2E Scorpio Broker");
  await page.getByLabel("Broker Vendor").selectOption("scorpio");
  await page.getByLabel("Broker Base URL").fill("http://127.0.0.1:19090");
  await page.getByRole("button", { name: "Save Broker Profile" }).click();

  await expect(page.getByRole("link", { name: "scorpio-e2e" })).toBeVisible();
  await page.getByRole("link", { name: "scorpio-e2e" }).click();
  await expect(page.getByRole("heading", { name: "Broker Capability Matrix" })).toBeVisible();
  await expect(page.getByText("scope_q")).toBeVisible();

  // Verify Read-Only Tools inventory page keeps machine tool names untranslated
  await page.getByRole("link", { name: "MCP Tools" }).click();
  await expect(page.getByText("query_entities")).toBeVisible();

  // Verify German & French i18n switch keeps machine identifiers intact
  const selector = page.getByLabel("Interface Language (EU Official BCP 47 Catalog)");
  await selector.selectOption("de");
  await expect(page.locator("html")).toHaveAttribute("lang", "de");
  await expect(page.getByRole("heading", { name: "MCP-Werkzeuginventar & Berechtigungsstatus" })).toBeVisible();
  await expect(page.getByText("query_entities")).toBeVisible();

  await page.getByLabel("Oberflächensprache (Offizieller EU-BCP-47-Katalog)").selectOption("fr");
  await expect(page.locator("html")).toHaveAttribute("lang", "fr");
  await expect(page.getByRole("heading", { name: "Inventaire des outils MCP et statut des permissions" })).toBeVisible();
  await expect(page.getByText("query_entities")).toBeVisible();

  // Restore English and verify non-verified EU locale displays fallback notice on Settings + Appearance toggle
  await page.getByLabel("Langue de l'interface (Catalogue officiel UE BCP 47)").selectOption("nl");
  await page.getByRole("link", { name: "Settings & Language", exact: true }).click();
  await expect(page.getByText(/Nederlands \(nl\) currently uses English fallback text/)).toBeVisible();

  const settingsAxe = await new AxeBuilder({ page }).analyze();
  expect(settingsAxe.violations).toEqual([]);
  await page.getByRole("banner").getByLabel("Interface Language (EU Official BCP 47 Catalog)").selectOption("en");
  await page.getByRole("link", { name: "Access & Tenants", exact: true }).click();
  const writePermBox = page.getByLabel("Allow entity creation & attribute updates (upsert/patch)");
  await expect(writePermBox).not.toBeChecked();
  await writePermBox.check();
  await expect(writePermBox).toBeChecked();
  await expect(page.getByText(/Governed Write Permissions enabled/)).toBeVisible();
  await writePermBox.uncheck();
  await expect(writePermBox).not.toBeChecked();
  // Human approval queue stays in Community; the workspace ABAC editor does not
  await expect(page.getByRole("heading", { name: "Human Operator Write Approvals" })).toBeVisible();
  await expect(page.locator("#workspace-abac-json")).toHaveCount(0);

  for (const vp of [
    { width: 768, height: 1024 },
    { width: 375, height: 812 },
  ]) {
    await page.setViewportSize(vp);
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(hasOverflow).toBe(false);
  }

  expect(consoleErrors).toEqual([]);
});
