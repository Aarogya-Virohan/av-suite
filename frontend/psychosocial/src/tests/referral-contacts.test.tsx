// @vitest-environment jsdom
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { calls, setRoutes } from './fake-api';
import { ReferralContacts } from '@/components/screening/ReferralContacts';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const URL = '/psychosocial/settings/referral-contacts';
const row = (over: object) => ({
  id: 'c1', name: 'Dr Iyer', role: 'Psychologist', phone: '+919876543210', email: null, note: null,
  archived: false, updated_at: '2026-12-01T10:00:00Z', updated_by_name: null, ...over,
});

describe('Referral contacts phone', () => {
  it('lists a saved number in the readable form', async () => {
    setRoutes({ [`GET ${URL}`]: [row({})] });
    renderAs(<ReferralContacts />, CAPS.admin, 'admin');
    expect(await screen.findByText('+91 98765 43210')).toBeInTheDocument();
  });

  it('lists an old number that cannot be read exactly as stored', async () => {
    setRoutes({ [`GET ${URL}`]: [row({ phone: '098-76 ext 5' })] });
    renderAs(<ReferralContacts />, CAPS.admin, 'admin');
    expect(await screen.findByText('098-76 ext 5')).toBeInTheDocument();
  });

  it('keeps the Phone label on the input and saves the number as E.164', async () => {
    setRoutes({ [`GET ${URL}`]: [], [`POST ${URL}`]: row({}) });
    const user = userEvent.setup();
    renderAs(<ReferralContacts />, CAPS.admin, 'admin');
    await user.click(await screen.findByRole('button', { name: /Add contact/ }));
    await user.type(screen.getByLabelText('Name'), 'Dr Iyer');
    await user.type(screen.getByLabelText('Role'), 'Psychologist');
    await user.type(screen.getByLabelText('Phone'), '+91 98765 43210');
    await user.click(screen.getAllByRole('button', { name: 'Add contact' }).at(-1)!);
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === URL)).toBe(true));
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ phone: '+919876543210' });
  });

  it('says the number is not valid before saving', async () => {
    setRoutes({ [`GET ${URL}`]: [] });
    const user = userEvent.setup();
    renderAs(<ReferralContacts />, CAPS.admin, 'admin');
    await user.click(await screen.findByRole('button', { name: /Add contact/ }));
    await user.type(screen.getByLabelText('Name'), 'Dr Iyer');
    await user.type(screen.getByLabelText('Role'), 'Psychologist');
    await user.type(screen.getByLabelText('Phone'), '12345');
    await user.click(screen.getAllByRole('button', { name: 'Add contact' }).at(-1)!);
    expect(await screen.findAllByText('Please enter a valid phone number.')).not.toHaveLength(0);
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
  });
});
