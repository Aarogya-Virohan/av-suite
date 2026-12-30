// @vitest-environment jsdom
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { calls, setRoutes } from './fake-api';
import { nav } from './next-mock';
import { consent, patient, summary } from './fixtures';
import PatientPage from '@/app/(staff)/patients/[id]/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const P = '/patients/p1';
let answer: unknown;
beforeEach(() => {
  nav.params = { id: 'p1' };
  setRoutes({
    [`GET ${P}`]: patient, [`GET ${P}/psychosocial/summary`]: () => answer, [`GET ${P}/psychosocial/sessions`]: [],
    [`GET ${P}/psychosocial/referral-actions`]: [], [`GET ${P}/psychosocial/trend`]: { patient_id: 'p1', series: [] },
    [`GET ${P}/psychosocial/consent`]: consent('none'), [`GET ${P}/psychosocial/schedules`]: [], [`GET ${P}/psychosocial/shares`]: [],
    'GET /psychosocial/link-requests': [],
  });
});

it('LIVE-D11: without results the PDF button is off and says why', async () => {
  answer = summary([]);
  renderAs(<PatientPage />, CAPS.therapist);
  expect(await screen.findByText('No completed screenings yet.')).toBeInTheDocument();
  const button = screen.getByRole('button', { name: 'PDF summary' });
  expect(button).toBeDisabled();
  expect(button).toHaveAccessibleDescription('The PDF summary is ready after the first completed screening.');
  await userEvent.click(button);
  expect(calls.some((c) => c.method === 'DOWNLOAD')).toBe(false);
});

it('LIVE-D11: a load error is not shown as "no results" and leaves the button on', async () => {
  answer = new Error('No connection');
  renderAs(<PatientPage />, CAPS.therapist);
  expect(await screen.findByText('Could not load results.')).toBeInTheDocument();
  expect(screen.queryByText('No completed screenings yet.')).toBeNull();
  expect(screen.getByRole('button', { name: 'PDF summary' })).toBeEnabled();
  answer = summary();
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByText('Latest result')).toBeInTheDocument();
  expect(await screen.findByText('/ 27')).toBeInTheDocument();
});
