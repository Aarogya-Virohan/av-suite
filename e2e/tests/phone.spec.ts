import { expect, test, type Page } from "@playwright/test";
import { RUN, T, apiToken, login, shot } from "./helpers";

// L-PHONE: the shared phone field (country code, +91 default, check mark, calm
// message), numbers found in any format, wa.me with digits only.
// Same run on 1440 px and 390 px (see playwright.config.ts).

const INVALID = "Please enter a valid phone number.";
// A number typed with a 0 in front, spaces and no country code: stored as +919811100123.
const TYPED = "098111 00123";
const STORED = "+919811100123";
const READABLE = "+91 98111 00123";

test.describe.configure({ mode: "serial" });

// One sign-in for the whole file (the sign-in form allows 8 tries in 5 minutes per account).
let page: Page;
test.beforeAll(async ({ browser }, info) => {
  const use = info.project.use;
  page = await browser.newPage({ viewport: use.viewport ?? undefined, isMobile: use.isMobile, hasTouch: use.hasTouch, timezoneId: "Asia/Kolkata", locale: "en-IN" });
  await login(page, T.crm);
});
test.afterAll(async () => {
  await page.close();
});

test("P1 patient: the phone field validates while typing and saves E.164", async ({}, info) => {
  await page.goto(`${T.crm}/patients`);
  await page.getByRole("button", { name: /add patient/i }).first().click();
  const form = page.locator("form").last();
  const box = form.locator('input[type="tel"]');
  const country = form.getByLabel("Country code");
  await expect(country).toHaveValue("IN");
  await expect(box).toBeVisible();
  await shot(page, info, "phone-patient", "Add Patient: phone field with +91 selected");

  // Typing: no nagging, no check mark yet.
  await box.fill("98111");
  await expect(form.getByTestId("phone-valid")).toHaveCount(0);
  await expect(form.getByRole("alert")).toHaveCount(0);
  // Leaving the field with a number that is not valid: calm message.
  await box.blur();
  await expect(form.getByText(INVALID)).toBeVisible();
  await shot(page, info, "phone-patient", "Invalid number: calm message under the field");

  // A valid number typed the way people type it: check mark at once.
  await box.fill(TYPED);
  await expect(form.getByTestId("phone-valid")).toBeVisible();
  await expect(form.getByText(INVALID)).toHaveCount(0);
  await shot(page, info, "phone-patient", "Valid number: check mark");

  await form.locator('input[placeholder="Rajesh"]').fill("Phone");
  await form.locator('input[placeholder="Kumar"]').fill(`Field ${RUN}`);
  await form.locator("textarea").first().fill("Phone field check");
  await form.getByLabel("Age (years)").fill("41");
  await form.locator('button[type="submit"]').click();
  await expect(page.getByText(/created successfully/i).first()).toBeVisible({ timeout: 20_000 });

  // Stored as E.164 (API), shown readable (screen).
  const token = await apiToken();
  const res = await fetch(`${T.api}/api/v1/patients?search=${encodeURIComponent(`Field ${RUN}`)}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const rows = ((await res.json()) as { data: Array<{ phone: string }> }).data;
  expect(rows.map((r) => r.phone)).toEqual([STORED]);

  // Search in three different typings finds the same patient.
  for (const query of ["9811100123", "+91 98111 00123", "098111 00123"]) {
    await page.getByPlaceholder(/search by patient name/i).fill(query);
    const row = page.getByRole("row", { name: new RegExp(`Field ${RUN}`) }).first();
    await expect(row).toBeVisible({ timeout: 15_000 });
    await expect(row.getByText(READABLE)).toBeVisible();
  }
  await shot(page, info, "phone-patient", "Found by search typed with 0, +91 and spaces");

  // WhatsApp: digits only, country code first.
  const row = page.getByRole("row", { name: new RegExp(`Field ${RUN}`) }).first();
  await page.evaluate(() => {
    (window as unknown as { __opened: string[] }).__opened = [];
    window.open = ((url?: string | URL) => {
      (window as unknown as { __opened: string[] }).__opened.push(String(url));
      return null;
    }) as typeof window.open;
  });
  await row.getByRole("button", { name: /WA/ }).click();
  const opened = await page.evaluate(() => (window as unknown as { __opened: string[] }).__opened);
  expect(opened[0]).toMatch(/^https:\/\/wa\.me\/919811100123\?text=/);
});

test("P2 patient: an invalid number is not saved", async ({}, info) => {
  await page.goto(`${T.crm}/patients`);
  await page.getByRole("button", { name: /add patient/i }).first().click();
  const form = page.locator("form").last();
  await form.locator('input[placeholder="Rajesh"]').fill("Bad");
  await form.locator('input[placeholder="Kumar"]').fill(`Phone ${RUN}`);
  await form.locator("textarea").first().fill("Invalid number check");
  await form.getByLabel("Age (years)").fill("41");
  await form.locator('input[type="tel"]').fill("12345");
  await form.locator('button[type="submit"]').click();
  await expect(form.getByText(INVALID)).toBeVisible();
  await expect(page.getByText(/created successfully/i)).toHaveCount(0);
  await shot(page, info, "phone-patient", "Save blocked with the calm message");
  // Nothing in the page says anything harsh.
  const text = (await form.innerText()).toLowerCase();
  for (const word of ["risky", "danger", "warning", "fatal", "denied", "expired"]) expect(text).not.toContain(word);
});

test("P3 lead: add a lead with an international number", async ({}, info) => {
  await page.goto(`${T.crm}/leads`);
  await page.locator("main button").filter({ has: page.locator("svg.lucide-plus") }).first().click();
  await page.locator("#lead-name").fill(`Phone Lead ${RUN}`);
  // Pasted with a country code: the country switches by itself.
  await page.locator("#lead-phone").fill("+44 20 7183 8750");
  await expect(page.getByLabel("Country code")).toHaveValue("GB");
  await expect(page.getByTestId("phone-valid")).toBeVisible();
  await shot(page, info, "phone-lead", "Lead form: +44 pasted, country switched, check mark");
  await page.locator('form button[type="submit"]').click();
  await expect(page.getByText(`Phone Lead ${RUN}`).first()).toBeVisible({ timeout: 20_000 });
  await page.getByPlaceholder(/search by name, phone/i).fill("+44 20 7183");
  await expect(page.getByText(`Phone Lead ${RUN}`).first()).toBeVisible();
  await expect(page.getByText("+44 20 7183 8750").first()).toBeVisible();
  await shot(page, info, "phone-lead", "Lead listed with the readable number");
});

test("P4 public booking: the same field, the number is checked before sending", async ({}, info) => {
  await page.goto(`${T.crm}/booking/av-demo-physio`);
  await page.getByRole("button", { name: "Physiotherapy Consultation" }).click();
  await page.locator('input[type="date"]').fill(new Date(Date.now() + 3 * 86400_000).toISOString().slice(0, 10));
  await page.getByRole("button", { name: /Next: Enter Details/i }).first().click();
  await expect(page.locator("#bk-phone")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByLabel("Country code")).toHaveValue("IN");
  await page.locator("#bk-phone").fill("98111");
  await page.locator("#bk-phone").blur();
  await expect(page.getByText(INVALID)).toBeVisible();
  await page.locator("#bk-phone").fill("09811100124");
  await expect(page.getByTestId("phone-valid")).toBeVisible();
  await shot(page, info, "phone-booking", "Public booking form: phone field with check mark");
  const horizontal = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(horizontal).toBe(false);
});

test("P5 settings: clinic phone uses the same field", async ({}, info) => {
  await page.goto(`${T.crm}/settings`);
  await expect(page.locator("#clinic-phone")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("phone-valid").first()).toBeVisible();
  await page.locator("#clinic-phone").scrollIntoViewIfNeeded();
  await shot(page, info, "phone-settings", "Settings: clinic phone with +91 and check mark");
  const horizontal = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(horizontal).toBe(false);
});
