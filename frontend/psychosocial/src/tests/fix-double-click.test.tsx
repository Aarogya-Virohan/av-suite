// @vitest-environment jsdom
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { calls, setRoutes } from './fake-api';
import { nav } from './next-mock';
import { detail } from './fixtures';
import SessionDetailPage from '@/app/(staff)/sessions/[id]/page';
import { ReferralContacts } from '@/components/screening/ReferralContacts';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const posts = (end: string) => calls.filter((c) => c.method === 'POST' && c.path.endsWith(end)).length;
let fails = false;
beforeEach(() => {
  fails = false;
});

it('BT-B6: a double click records a referral action once, and it can be sent again after an error', async () => {
  nav.params = { id: 's1' };
  setRoutes({
    'GET /psychosocial/sessions/s1': detail(),
    'GET /psychosocial/share-options': { resources: [], advice_chips: [], advice_max: 3, custom_links_max: 2 },
    'GET /psychosocial/referral-contacts': [],
    'POST /psychosocial/sessions/s1/referral-actions': () => (fails ? new Error('No connection') : { id: 'r1' }),
  });
  fails = true;
  renderAs(<SessionDetailPage />, CAPS.therapist);
  fireEvent.change(await screen.findByLabelText('Record what you did'), { target: { value: 'other' } });
  const button = screen.getByRole('button', { name: 'Save action' });
  // Two presses before React has drawn anything, as in a fast double click.
  fireEvent.submit(button.closest('form')!);
  fireEvent.submit(button.closest('form')!);
  await waitFor(() => expect(button).toBeEnabled());
  expect(posts('/referral-actions')).toBe(1);
  fails = false;
  fireEvent.submit(button.closest('form')!);
  await waitFor(() => expect(posts('/referral-actions')).toBe(2));
});

it('BT-B6: a double click adds a referral contact once', async () => {
  setRoutes({
    'GET /psychosocial/settings/referral-contacts': [],
    'POST /psychosocial/settings/referral-contacts': { id: 'c1', name: 'Dr Rao', role: 'GP' },
  });
  renderAs(<ReferralContacts />, CAPS.admin);
  fireEvent.click(screen.getByRole('button', { name: 'Add contact' }));
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Dr Rao' } });
  fireEvent.change(screen.getByLabelText('Role'), { target: { value: 'GP' } });
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'rao@example.in' } });
  const form = screen.getByLabelText('Name').closest('form')!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  await waitFor(() => expect(posts('/referral-contacts')).toBeGreaterThan(0));
  await new Promise((r) => setTimeout(r, 30));
  expect(posts('/referral-contacts')).toBe(1);
});
