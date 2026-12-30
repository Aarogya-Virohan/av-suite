// @vitest-environment jsdom
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { ApiError, called, calls, setRoutes } from './fake-api';
import { sentLink } from './fixtures';
import LinksPage from '@/app/(staff)/links/page';
import { SharedReports } from '@/components/screening/ShareReport';
import { PatientSchedules } from '@/components/screening/Schedules';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const share = { id: 'sh1', assignment_id: 'a1', state: 'active', created_at: '2026-12-02T10:00:00Z', expires_at: '2026-12-20T10:00:00Z', shared_by_name: 'Arjun', birth_year_check: true, first_opened_at: null, open_count: 0, advice: null, resource_titles: [] };
const dialog = () => screen.getByRole('alertdialog');

it('BT-D5: a failed Stop sharing says so, keeps the question open and works on the next try', async () => {
  let answer: unknown = new ApiError(500, 'Request failed (500).', null);
  setRoutes({ 'GET /patients/p1/psychosocial/shares': [share], 'POST /psychosocial/shares/sh1/revoke': () => answer });
  renderAs(<SharedReports patientId="p1" />, CAPS.therapist);
  await userEvent.click(await screen.findByRole('button', { name: 'Stop sharing' }));
  await userEvent.click(within(dialog()).getByRole('button', { name: 'Stop sharing' }));
  expect(await within(dialog()).findByRole('alert')).toHaveTextContent('Could not stop sharing. The patient may still be able to open the report.');
  expect(dialog()).not.toHaveTextContent('500');
  answer = { ...share, state: 'revoked' };
  await userEvent.click(within(dialog()).getByRole('button', { name: 'Stop sharing' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
});

it('BT-D5: closing after an error forgets the old message', async () => {
  setRoutes({ 'GET /patients/p1/psychosocial/shares': [share], 'POST /psychosocial/shares/sh1/revoke': new ApiError(0, 'x', 'NETWORK') });
  renderAs(<SharedReports patientId="p1" />, CAPS.therapist);
  const open = await screen.findByRole('button', { name: 'Stop sharing' });
  await userEvent.click(open);
  await userEvent.click(within(dialog()).getByRole('button', { name: 'Stop sharing' }));
  await within(dialog()).findByRole('alert');
  await userEvent.keyboard('{Escape}');
  expect(screen.queryByRole('alertdialog')).toBeNull();
  await userEvent.click(open);
  expect(within(dialog()).queryByRole('alert')).toBeNull();
});

it('S-confirm: Cancel link names the patient, focuses the safe button and changes nothing until confirmed', async () => {
  setRoutes({
    'GET /psychosocial/assignments': [sentLink({ patient_name: 'Can Cancel' })], 'GET /psychosocial/link-requests': [], 'GET /psychosocial/due': [],
    'POST /psychosocial/assignments/a1/cancel': {},
  });
  renderAs(<LinksPage />, CAPS.therapist);
  const button = (await screen.findAllByRole('button', { name: 'Cancel link for Can Cancel' }))[0];
  await userEvent.click(button);
  expect(dialog()).toHaveTextContent('The PHQ-9 link sent to Can Cancel will stop working.');
  expect(within(dialog()).getByRole('button', { name: 'Keep link' })).toHaveFocus();
  await userEvent.click(within(dialog()).getByRole('button', { name: 'Keep link' }));
  expect(screen.queryByRole('alertdialog')).toBeNull();
  expect(button).toHaveFocus();
  expect(called('POST', '/psychosocial')).toBe(false);
  await userEvent.click(button);
  await userEvent.dblClick(within(dialog()).getByRole('button', { name: 'Cancel link' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1);
});

it('S-confirm: Stop repeating asks first', async () => {
  const schedule = { id: 'sc1', patient_id: 'p1', instrument_id: 'phq9', short_name: 'PHQ-9', interval_days: 28, state: 'upcoming', next_due_at: '2026-12-29T10:00:00Z', last_completed_at: null, created_at: '2026-12-01T10:00:00Z', created_by_name: null };
  setRoutes({ 'GET /patients/p1/psychosocial/schedules': [schedule], 'POST /psychosocial/schedules/sc1/stop': {} });
  renderAs(<PatientSchedules patientId="p1" onSendDue={() => {}} />, CAPS.therapist);
  await userEvent.click(await screen.findByRole('button', { name: 'Stop repeating PHQ-9' }));
  expect(called('POST', '/psychosocial')).toBe(false);
  await userEvent.click(within(dialog()).getByRole('button', { name: 'Stop repeating' }));
  await waitFor(() => expect(called('POST', '/psychosocial/schedules/sc1/stop')).toBe(true));
});
