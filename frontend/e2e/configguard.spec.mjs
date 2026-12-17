import { test, expect } from "@playwright/test";

test("full user workflow: login, app create, YAML validate/save/delete, drift check, rollback", async ({ page }) => {
  // 1. Login as Admin
  await page.goto("/login");
  await expect(page.getByText("ConfigGuard")).toBeVisible();
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByText("Configuration Control Plane")).toBeVisible();

  // 2. Register a new app on Overview page
  await page.getByPlaceholder("New app slug (e.g. billing)").fill("e2e-service");
  await page.getByPlaceholder("Description").fill("Playwright E2E test service");
  await page.getByRole("button", { name: "Add App" }).click();
  await expect(page.getByText("Application registered successfully.")).toBeVisible();

  // 3. Navigate to YAML Editor & Validator
  await page.getByRole("link", { name: "YAML Editor & Validator" }).click();
  await expect(page.getByText("YAML Editor & 3-Layer Validator")).toBeVisible();

  // Validate seeded ecommerce/development
  await page.getByRole("button", { name: "Validate (3-Layer)" }).click();
  await expect(page.getByText("All Checks Passed")).toBeVisible();

  // Edit description and save v2 of ecommerce/development
  await page.getByPlaceholder("Describe this configuration change...").fill("E2E version 2 snapshot");
  await page.getByRole("button", { name: "Save Version" }).click();
  await expect(page.getByText("Saved configuration as v2.")).toBeVisible();

  // Switch to e2e-service, create config.yaml, then delete it with confirmation
  const appSelect = page.locator("select").first();
  const e2eOption = await appSelect.locator("option", { hasText: "App: e2e-service" }).getAttribute("value");
  await appSelect.selectOption(e2eOption);
  await expect(page.getByText("New config.yaml")).toBeVisible();

  await page.getByRole("button", { name: "Create Config" }).click();
  await expect(page.getByText("Created config.yaml v1")).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("Configuration deleted.")).toBeVisible();

  // 4. Navigate to Drift Detection
  await page.getByRole("link", { name: "Drift Detection" }).click();
  await expect(page.getByText("Environment Drift Detection")).toBeVisible();
  await expect(page.getByText("Policy Classification Breakdown")).toBeVisible();

  // 5. Navigate to History & Audit, select auth-service / development, and rollback to v1
  await page.getByRole("link", { name: "History & Audit" }).click();
  await expect(page.getByText("Version Lineage —")).toBeVisible();
  const cfgSelect = page.locator("select").first();
  const authDevOption = await cfgSelect.locator("option", { hasText: "auth-service / development" }).getAttribute("value");
  await cfgSelect.selectOption(authDevOption);
  await expect(page.getByText("Version Lineage — auth-service/development")).toBeVisible();
  await page.getByRole("button", { name: "Rollback" }).first().click();
  await expect(page.getByText("Rolled back to v1 (created new active v3).")).toBeVisible();
  await expect(page.locator("code", { hasText: "CONFIG_ROLLBACK" }).first()).toBeVisible();

  // 6. Navigate to Live Observability
  await page.getByRole("link", { name: "Live Observability" }).click();
  await expect(page.getByText("Live Observability & Prometheus Telemetry")).toBeVisible();
  await expect(page.getByText("Total API Requests")).toBeVisible();
});
