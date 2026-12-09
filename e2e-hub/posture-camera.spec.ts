/**
 * Issue 4 (Shivank sir): Posture photos come from the live camera only.
 * No gallery or file upload anywhere; after a photo there is a preview and
 * "Retake"; with no camera (a desktop, or permission not given) the person
 * sees one calm message. Needs the hub stack and the demo seed (see README).
 */
import { test, expect, devices, chromium, type Page } from '@playwright/test';

const PASS = process.env.AV_SEED_PASSWORD || '';
const CHROME = process.env.CHROME || '/usr/bin/google-chrome';
const API = process.env.HUB_API || 'http://localhost:8000/api/v1';
const MESSAGE = 'Please open this on your phone and allow the camera to take photos.';
const SHOTS = process.env.SHOTS_DIR || 'shots';

let cachedPatient: string | undefined;
async function patientId(): Promise<string> {
  if (cachedPatient) return cachedPatient;
  const login = await fetch(`${API}/auth/login`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'admin@physiodemo.in', password: PASS }),
  }).then((r) => r.json());
  const token = (login.data ?? login).access_token;
  const list = await fetch(`${API}/patients?limit=1`, { headers: { authorization: `Bearer ${token}` } }).then((r) => r.json());
  const rows = list.data?.items ?? list.data ?? list.items ?? list;
  cachedPatient = rows[0].id as string;
  return cachedPatient;
}

async function openPosture(page: Page, id: string) {
  await page.goto('/crm/login');
  await page.getByLabel('Email Address').fill('admin@physiodemo.in');
  await page.getByLabel('Password', { exact: true }).fill(PASS);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/crm\/dashboard/);
  await page.goto(`/posture/analyze?patient_id=${id}&return=/crm/patients/${id}`);
  await expect(page.getByText('From the CRM')).toBeVisible();
}

test.describe('desktop: no camera path, calm message, no upload', () => {
  test('no file input and no upload wording; the message is shown for each photo', async ({ page }) => {
    await openPosture(page, await patientId());
    await expect(page.locator('input[type="file"]')).toHaveCount(0);
    await expect(page.getByText(/upload/i)).toHaveCount(0);
    await expect(page.getByText(MESSAGE)).toHaveCount(3);
    await page.screenshot({ path: `${SHOTS}/posture-camera-desktop.png` });
  });
});

// A phone: touch, small screen, and a fake camera stream so no real device is needed.
const { defaultBrowserType: _ignored, ...PHONE } = devices['iPhone 13'];
async function phone(opts: { fakeCamera: boolean }) {
  const browser = await chromium.launch({
    executablePath: CHROME,
    args: opts.fakeCamera ? ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] : [],
  });
  const context = await browser.newContext({ ...PHONE, permissions: opts.fakeCamera ? ['camera'] : [] });
  return { browser, page: await context.newPage() };
}

test.describe('phone: live camera only', () => {
  test('take a photo: preview with Retake, still no file input', async () => {
    const { browser, page } = await phone({ fakeCamera: true });
    await openPosture(page, await patientId());
    await expect(page.locator('input[type="file"]')).toHaveCount(0);
    await expect(page.getByText(/upload/i)).toHaveCount(0);
    await expect(page.getByText(MESSAGE)).toHaveCount(0);
    await page.getByRole('button', { name: 'Use camera' }).first().click();
    await expect(page.getByText('Front view')).toBeVisible();
    // The setup sheet opens on the first camera of a visit.
    const gotIt = page.getByRole('button', { name: 'Got it' });
    if (await gotIt.count()) await gotIt.click();
    const shutter = page.getByRole('button', { name: 'Capture', exact: true });
    await expect(shutter).toBeEnabled({ timeout: 15000 });
    await shutter.click();
    await expect(page.getByRole('img', { name: 'Front photograph' })).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole('button', { name: 'Retake' }).first()).toBeVisible();
    await expect(page.locator('input[type="file"]')).toHaveCount(0);
    await page.screenshot({ path: `${SHOTS}/posture-camera-phone-preview.png` });
    await browser.close();
  });

  test('camera refused: the calm message, not a gallery', async () => {
    const { browser, page } = await phone({ fakeCamera: false });
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('no', 'NotAllowedError'));
    });
    await openPosture(page, await patientId());
    await page.getByRole('button', { name: 'Use camera' }).first().click();
    await expect(page.getByText(MESSAGE).first()).toBeVisible();
    await expect(page.locator('input[type="file"]')).toHaveCount(0);
    await expect(page.getByText(/upload/i)).toHaveCount(0);
    await browser.close();
  });
});
