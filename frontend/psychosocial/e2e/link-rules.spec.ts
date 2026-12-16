/**
 * Link rules of 6 Dec 2026: 24 hours, "Ask for a new link", clinic approval,
 * submitted links, and a picked repeat month.
 *
 * Ending a link early needs the database: set E2E_DATABASE_URL to the local
 * test database (psql form). The tests are skipped without it.
 */
import { execFileSync } from 'node:child_process';
import { expect, test } from '@playwright/test';
import { assignVia, completeVia, makeClinic, shot, signIn, watch } from './support';

const DB = process.env.E2E_DATABASE_URL ?? '';

function endLinksOf(patientId: string) {
  if (!/@(localhost|127\.0\.0\.1)[:/]/.test(DB)) throw new Error('E2E_DATABASE_URL must be a local database');
  if (!/^[0-9a-f-]{36}$/.test(patientId)) throw new Error('unexpected patient id');
  execFileSync('psql', [DB, '-v', 'ON_ERROR_STOP=1', '-c',
    `UPDATE psychosocial_assignments SET expires_at = now() - interval '1 minute' WHERE patient_id = '${patientId}'`]);
}

test('a stopped link: the patient asks, the clinic approves, answers arrive', async ({ page, browser, request }) => {
  test.skip(!DB, 'needs E2E_DATABASE_URL');
  const clinic = await makeClinic(request);
  const path = await assignVia(request, clinic.therapistToken, clinic.patientId, ['gad7']);
  endLinksOf(clinic.patientId);

  const patient = await (await browser.newContext()).newPage();
  await patient.setViewportSize(page.viewportSize()!);
  const patientProblems = watch(patient, [409, 410]);
  await patient.goto(path);
  await expect(patient.getByRole('heading', { name: 'This link is no longer active' })).toBeVisible();
  await expect(patient.getByText('You can ask the clinic for a new one.')).toBeVisible();
  await expect(patient.getByText(/expired/i)).toHaveCount(0);
  await shot(patient, 'link-1-no-longer-active');
  await patient.getByRole('button', { name: 'Ask for a new link' }).click();
  await expect(patient.getByRole('heading', { name: 'Your request has been sent' })).toBeVisible();
  await shot(patient, 'link-2-request-sent');
  await patient.reload();
  await expect(patient.getByRole('heading', { name: 'Your request has been sent' })).toBeVisible();
  await expect(patient.getByRole('button', { name: 'Ask for a new link' })).toHaveCount(0);

  const problems = watch(page);
  await signIn(page, clinic.adminEmail, clinic.password);
  await page.goto('/links');
  const panel = page.getByRole('region', { name: /New link requests/ });
  await expect(panel).toContainText(`${clinic.patientFirst} ${clinic.patientLast}`);
  await expect(page.getByText('New link requested').filter({ visible: true }).first()).toBeVisible();
  await shot(page, 'link-3-staff-approval');
  await panel.getByRole('button', { name: /^Approve new link/ }).click();
  const done = page.getByRole('dialog', { name: 'Request approved' });
  await expect(done.getByText('The link is working again')).toBeVisible();
  await expect(done.getByRole('link', { name: 'Tell them on WhatsApp' })).toBeVisible();
  await shot(page, 'link-4-approved');
  await done.getByRole('button', { name: 'Close' }).click();
  await expect(panel).toHaveCount(0);

  await patient.getByRole('button', { name: 'Check again' }).click();
  await expect(patient.getByRole('button', { name: 'Continue' })).toBeVisible();
  await shot(patient, 'link-5-working-again');

  await completeVia(request, path, 'gad7', [1, 1, 1, 1, 1, 1, 1]);
  await patient.reload();
  const received = patient.getByRole('heading', { name: 'Your answers have been received. Thank you.' });
  await expect(received).toBeVisible();
  await expect(patient.getByRole('button')).toHaveCount(0);
  await shot(patient, 'link-6-submitted');
  endLinksOf(clinic.patientId);
  await patient.reload();
  await expect(received).toBeVisible();
  await expect(patient.getByRole('button')).toHaveCount(0);

  expect(problems).toEqual([]);
  expect(patientProblems).toEqual([]);
});

test('the clinic declines and the link stays closed', async ({ page, browser, request }) => {
  test.skip(!DB, 'needs E2E_DATABASE_URL');
  const clinic = await makeClinic(request);
  const path = await assignVia(request, clinic.therapistToken, clinic.patientId, ['phq9']);
  endLinksOf(clinic.patientId);
  const patient = await (await browser.newContext()).newPage();
  await patient.goto(path);
  await patient.getByRole('button', { name: 'Ask for a new link' }).click();
  await expect(patient.getByRole('heading', { name: 'Your request has been sent' })).toBeVisible();

  await signIn(page, clinic.therapistEmail, clinic.password);
  await page.goto(`/patients/${clinic.patientId}`);
  await expect(page.getByRole('region', { name: /New link requests/ })).toBeVisible();
  await expect(page.getByText(/Link no longer active since/)).toBeVisible();
  await shot(page, 'link-7-patient-page');
  await page.getByRole('button', { name: /^Decline new link/ }).click();
  await expect(page.getByText('Request declined. The link stays closed.')).toBeVisible();
  await patient.getByRole('button', { name: 'Check again' }).click();
  await expect(patient.getByRole('button', { name: 'Ask for a new link' })).toBeVisible();
});

test('repeat: pick a month, up to 12 months ahead', async ({ page, request }) => {
  const clinic = await makeClinic(request);
  const problems = watch(page);
  await signIn(page, clinic.therapistEmail, clinic.password);
  await page.goto(`/patients/${clinic.patientId}`);
  await page.getByRole('button', { name: 'Send screener' }).first().click();
  const drawer = page.getByRole('dialog', { name: 'Send a screener' });
  await expect(drawer.getByLabel('Link expires after')).toHaveCount(0);
  await expect(drawer.getByText('The link works for 24 hours from the moment you create it.')).toBeVisible();
  await drawer.getByText('PHQ-9', { exact: false }).first().click();
  await expect(drawer.getByRole('radio', { name: 'Just once' })).toBeChecked();
  await expect(drawer.getByRole('radio', { name: 'Every 4 weeks' })).toHaveCount(0);
  await drawer.getByRole('button', { name: 'Repeat', exact: true }).click();
  for (const name of ['Just once', 'Every 2 weeks', 'Every 4 weeks', 'Every 6 months', 'Choose a date']) {
    await expect(drawer.getByRole('radio', { name })).toHaveCount(1);
  }
  // Selecting a gap changes colours only: no chip moves or changes size.
  const chips = ['Every 2 weeks', 'Every 4 weeks', 'Every 6 months'].map((name) =>
    drawer.locator('label').filter({ has: page.getByRole('radio', { name }) }),
  );
  const sizes = async () => Promise.all(chips.map((c) => c.boundingBox()));
  const before = await sizes();
  await chips[0].click();
  await expect(drawer.getByRole('radio', { name: 'Every 2 weeks' })).toBeChecked();
  expect(await sizes()).toEqual(before);
  expect(before[0]!.height).toBe(before[2]!.height);
  await drawer.getByText('Choose a date', { exact: true }).click();
  await expect(drawer.getByText('Choose a date to see when it is due again.')).toBeVisible();
  // Closed without a date: back to the last gap, never stuck on an empty date.
  await drawer.getByRole('button', { name: 'Hide calendar' }).click();
  await expect(drawer.getByRole('radio', { name: 'Every 2 weeks' })).toBeChecked();
  await expect(drawer.getByRole('group', { name: 'Month' })).toHaveCount(0);
  await drawer.getByRole('button', { name: 'Show calendar' }).click();
  await drawer.getByRole('button', { name: 'Create link' }).click();
  await expect(drawer.getByRole('alert')).toHaveText('Please choose a date.');
  const months = drawer.getByRole('group', { name: 'Month' }).getByRole('button');
  await expect(months).toHaveCount(12);
  await months.nth(6).click();
  await expect(drawer.getByText(/Due again on .* then every 7 months until you stop it\./)).toBeVisible();
  // Closed with a date: the date stays chosen and shows on the row.
  await drawer.getByText('Choose a date', { exact: true }).click();
  await expect(drawer.getByRole('group', { name: 'Month' })).toHaveCount(0);
  await expect(drawer.getByRole('radio', { name: 'Choose a date' })).toBeChecked();
  await expect(drawer.getByText(/Due again on .* then every 7 months until you stop it\./)).toBeVisible();
  await drawer.getByRole('button', { name: 'Show calendar' }).click();
  await drawer.getByText(/Due again on/).scrollIntoViewIfNeeded();
  await shot(page, 'link-8-repeat-picker');
  await drawer.getByLabel('Date', { exact: true }).fill('2020-01-01');
  await drawer.getByRole('button', { name: 'Create link' }).click();
  await expect(drawer.getByRole('alert')).toHaveText('Please choose a date after today.');
  await months.nth(6).click();
  await drawer.getByRole('button', { name: 'Create link' }).click();
  const ready = page.getByRole('dialog', { name: 'Send the link' });
  await expect(ready.getByText(/works for 24 hours, until/).first()).toBeVisible();
  await shot(page, 'link-9-link-ready');
  await ready.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByRole('heading', { name: 'Repeat schedule' })).toBeVisible();
  await expect(page.getByText('every 7 months')).toBeVisible();
  expect(problems).toEqual([]);
});
