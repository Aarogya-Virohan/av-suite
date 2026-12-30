import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import LeadsPage from '../../app/(dashboard)/leads/page';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';

vi.mock('sonner', () => ({ toast: { error: vi.fn(), success: vi.fn(), info: vi.fn() } }));
vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), usePathname: () => '/leads', useSearchParams: () => new URLSearchParams() }));
vi.mock('../../lib/api-client', async (original) => ({
  ...(await original<typeof import('../../lib/api-client')>()),
  apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn() },
}));

const post = vi.mocked(apiClient.post);
const patch = vi.mocked(apiClient.patch);
const lead = (id: string, name: string, stage: string, patient: string | null = null) => ({
  id, clinic_id: 'c', name, phone: '+919811111111', email: null, source: null, stage, notes: null, lost_reason: stage === 'lost' ? 'other' : null,
  lost_remark: null, assigned_to: null, converted_patient_id: patient, created_at: '2026-12-29T20:00:00Z', updated_at: '2026-12-30T05:00:00Z',
});
const ALL = { 'leads.view': 'all', 'leads.edit': 'all', 'leads.convert': 'all' };
let leads: ReturnType<typeof lead>[];

async function show(view: string, capabilities: Record<string, string> = ALL) {
  useAuthStore.setState({ capabilities, isAuthenticated: true, role: 'front_desk' } as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}><LeadsPage /></QueryClientProvider>);
  await screen.findByLabelText('Stage for Amit');
  if (view === 'board') fireEvent.click(screen.getByRole('button', { name: 'Kanban' }));
  await screen.findByLabelText('Stage for Amit');
}
const stage = (name: string) => screen.getByLabelText(`Stage for ${name}`) as HTMLSelectElement;
const choices = (name: string) => [...stage(name).options].map((o) => o.text);
const choose = (name: string, value: string) => fireEvent.change(stage(name), { target: { value } });

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(console, 'error').mockImplementation(() => {});
  leads = [lead('l1', 'Amit', 'contacted'), lead('l2', 'Ritu', 'converted', 'p9'), lead('l3', 'Old', 'converted'), lead('l4', 'Gone', 'lost')];
  vi.mocked(apiClient.get).mockImplementation(async (url: string) =>
    (url === '/leads' ? { data: { items: leads, total: leads.length } } : { data: { data: [] } }) as never);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

// The list also draws the cards of a narrow screen: same rows, other classes.
describe.each(['list', 'board'])('stage "Converted" on the %s', (view) => {
  it('opens the Convert window; Cancel leaves the old stage and sends nothing', async () => {
    await show(view);
    choose('Amit', 'converted');
    const d = within(screen.getByRole('dialog', { name: 'Convert to patient' }));
    expect(stage('Amit').value).toBe('contacted');
    fireEvent.click(d.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(stage('Amit').value).toBe('contacted');
    expect([patch.mock.calls.length, post.mock.calls.length]).toEqual([0, 0]);
  });

  it('the stage changes when the patient was made, not when it failed', async () => {
    await show(view);
    choose('Amit', 'converted');
    fireEvent.change(screen.getByLabelText('Age (years)'), { target: { value: '40' } });
    post.mockRejectedValueOnce(new Error('No connection'));
    fireEvent.click(screen.getByRole('button', { name: 'Convert to patient' }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(stage('Amit').value).toBe('contacted');
    post.mockImplementationOnce(async () => {
      leads = [lead('l1', 'Amit', 'converted', 'p1'), ...leads.slice(1)];
      return { data: { lead: leads[0], patient_id: 'p1' } } as never;
    });
    await waitFor(() => expect((screen.getByRole('button', { name: 'Convert to patient' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: 'Convert to patient' }));
    await waitFor(() => expect(stage('Amit').value).toBe('converted'));
    expect(post).toHaveBeenLastCalledWith('/leads/l1/convert', { first_name: 'Amit', last_name: '', age: 40 });
    expect(patch).not.toHaveBeenCalled();
  });

  it('without the right to convert it is not offered; converted leads still show it', async () => {
    await show(view, { 'leads.view': 'all', 'leads.edit': 'all' });
    expect(choices('Amit')).toEqual(['New', 'Contacted', 'Qualified', 'Lost']);
    for (const name of ['Ritu', 'Old']) {
      expect([stage(name).value, stage(name).selectedOptions[0].text, stage(name).disabled]).toEqual(['converted', 'Converted', true]);
    }
  });

  it('with the right it is offered, but not for a lost lead (it has no Convert button either)', async () => {
    await show(view);
    expect(choices('Amit')).toContain('Converted');
    expect(choices('Gone')).toEqual(['New', 'Contacted', 'Qualified', 'Lost']);
  });

  it('the other stages work as before', async () => {
    patch.mockResolvedValue({ data: leads[0] } as never);
    await show(view);
    choose('Amit', 'qualified');
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    expect(patch.mock.calls[0]).toEqual(['/leads/l1', { stage: 'qualified' }]);
    choose('Amit', 'lost');
    expect(screen.getByRole('dialog', { name: 'Mark lead as lost' })).toBeTruthy();
  });
});
