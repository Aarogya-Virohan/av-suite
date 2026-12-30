import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { PRIORITY_TEXT, canSeePriority, formatPriorityTime } from './priority';
import { PriorityContactStrip, PriorityContactsCard } from './PriorityContacts';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn() }, apiErrorCode: vi.fn() }));

const get = vi.mocked(apiClient.get);
const PLAN = { data: { data: [{ product_key: 'psycho-social-screening', status: 'enabled', is_effective: true }] } };
const ITEM = { session_id: 's1', patient_id: 'p1', patient_name: 'Asha Rao', short_name: 'PHQ-9', status: 'completed', activity_at: '2026-12-19T04:30:00Z' };

function answer(priority: unknown) {
  get.mockImplementation(async (url: string) => {
    if (url === '/marketplace/installed') return PLAN as never;
    if (url === '/psychosocial/priority') {
      if (priority instanceof Error) throw priority;
      return { data: { data: priority } } as never;
    }
    throw new Error(`unexpected ${url}`);
  });
}

function signIn(role: string | null, capabilities: Record<string, string>) {
  useAuthStore.setState({ role: role as never, capabilities, isAuthenticated: true });
}

function show(node: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>);
}

const priorityCalls = () => get.mock.calls.filter(([url]) => url === '/psychosocial/priority').length;

beforeEach(() => {
  get.mockReset();
});
afterEach(() => cleanup());

describe('canSeePriority', () => {
  const plan = new Set(['psycho-social-screening']);
  it('needs screening.view own or all and the product', () => {
    expect(canSeePriority('admin', { 'screening.view': 'all' }, plan)).toBe(true);
    expect(canSeePriority('therapist', { 'screening.view': 'own' }, plan)).toBe(true);
    expect(canSeePriority('admin', { 'screening.view': 'none' }, plan)).toBe(false);
    expect(canSeePriority('admin', { 'screening.view': 'all' }, new Set(['crm']))).toBe(false);
    expect(canSeePriority('admin', { 'screening.view': 'all' }, undefined)).toBe(false);
  });
  it('never before the capabilities are loaded, never for front desk', () => {
    expect(canSeePriority('admin', {}, plan)).toBe(false);
    expect(canSeePriority(null, { 'screening.view': 'all' }, plan)).toBe(false);
    expect(canSeePriority('front_desk', { 'screening.view': 'all' }, plan)).toBe(false);
  });
});

describe('dashboard card and patient strip', () => {
  it('shows the patient, the time and the screening link', async () => {
    signIn('admin', { 'screening.view': 'all' });
    answer([ITEM]);
    show(<PriorityContactsCard />);
    expect(await screen.findByText(PRIORITY_TEXT.title)).toBeTruthy();
    expect(screen.getByText(PRIORITY_TEXT.dashboard)).toBeTruthy();
    expect(screen.getByText('Asha Rao')).toBeTruthy();
    const card = screen.getByTestId('priority-contacts');
    expect(card.textContent).not.toMatch(/PHQ|score|question|answer:/i);
  });

  it('patient strip only for that patient', async () => {
    signIn('therapist', { 'screening.view': 'all' });
    answer([ITEM]);
    show(<PriorityContactStrip patientId="p1" />);
    expect(await screen.findByText(PRIORITY_TEXT.patient)).toBeTruthy();
    cleanup();
    show(<PriorityContactStrip patientId="p2" />);
    await waitFor(() => expect(priorityCalls()).toBeGreaterThan(0));
    expect(screen.queryByTestId('priority-strip')).toBeNull();
  });

  it('empty or failed: nothing', async () => {
    signIn('admin', { 'screening.view': 'all' });
    answer([]);
    const { container } = show(<PriorityContactsCard />);
    await waitFor(() => expect(priorityCalls()).toBe(1));
    expect(container.textContent).toBe('');
    cleanup();
    get.mockReset();
    answer(new Error('boom'));
    const again = show(<PriorityContactsCard />);
    await waitFor(() => expect(priorityCalls()).toBe(1));
    expect(again.container.textContent).toBe('');
  });

  it('no request for front desk, without access or before loading', async () => {
    for (const [role, caps] of [
      ['front_desk', { 'screening.view': 'all' }],
      ['admin', { 'screening.view': 'none' }],
      ['admin', {}],
    ] as const) {
      signIn(role, caps);
      answer([ITEM]);
      show(<PriorityContactsCard />);
      await waitFor(() => expect(get).toHaveBeenCalledWith('/marketplace/installed'));
      await new Promise((r) => setTimeout(r, 20));
      expect(priorityCalls()).toBe(0);
      cleanup();
      get.mockReset();
    }
  });

  it('texts are calm', () => {
    const all = Object.values(PRIORITY_TEXT).join(' ').toLowerCase();
    for (const word of ['risk', 'suicide', 'self-harm', 'danger', 'warning']) expect(all).not.toContain(word);
  });
});

describe('contact today: the whole name and the time (CRM-03, LIVE-E6)', () => {
  it('never cuts the name', async () => {
    signIn('admin', { 'screening.view': 'all' });
    answer([{ ...ITEM, patient_name: 'Venkatanarasimharajuvaripeta Subrahmanyeswara Rao' }]);
    show(<PriorityContactsCard />);
    const name = await screen.findByText(/^Venkatanarasimharaju/);
    expect(name.className).not.toMatch(/truncate|line-clamp|text-ellipsis/);
  });
  it('writes the India time as 06:00 PM', () => {
    expect(formatPriorityTime('2026-12-30T12:30:00Z')).toBe('30 Dec, 06:00 PM');
  });
});
