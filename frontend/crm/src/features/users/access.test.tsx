import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { type AccessItem, changesToSend, summarise, viewItem } from './access';
import { UserAccessSlideOver } from './components/UserAccessSlideOver';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), put: vi.fn(), post: vi.fn() }, apiErrorCode: vi.fn() }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

const get = vi.mocked(apiClient.get);
const put = vi.mocked(apiClient.put);
const post = vi.mocked(apiClient.post);

const item = (key: string, label: string, state: AccessItem['state'] = 'off', extra: Partial<AccessItem> = {}): AccessItem => ({
  key, label, description: `${label} line`, state, available: true, note: null, standard: false, ...extra,
});
const screening = item('screening_answers', 'See screening answers');

describe('access rules in the form', () => {
  const base = { role: 'admin', tools: [] as never[], toolsBefore: [] as never[] };

  it('the screening switch needs its tool', () => {
    expect(viewItem(screening, {}, base)).toMatchObject({ locked: true, state: 'off' });
    expect(changesToSend({ screening_answers: true }, [])).toEqual({});
  });

  it('a therapist gets answers with the tool; another admin does not', () => {
    const ticked = { ...base, tools: ['psycho-social-screening' as const] };
    expect(viewItem(screening, {}, { ...ticked, role: 'therapist' }).state).toBe('on');
    expect(viewItem(screening, {}, ticked).state).toBe('off');
  });

  it('summary lists what the person can and cannot do', () => {
    const options = { role: 'front_desk', areas: [item('patients', 'Patients', 'on'), item('leads', 'Leads', 'partial'), item('clinical', 'Clinical records', 'off', { available: false })], additional: [item('export_data', 'Export data')] };
    expect(summarise(options, { export_data: true }, { role: 'front_desk', tools: [], toolsBefore: [], toolsAvailable: { 'posture-tool': false, 'exercise-library': false, 'psycho-social-screening': false } })).toEqual({
      can: ['Patients', 'Leads (partly)', 'Export data'],
      cannot: ['Clinical records'],
    });
  });
});

const response = {
  user_id: 'u1',
  name: 'Ravi Kumar',
  role: 'front_desk',
  areas: [
    item('patients', 'Patients', 'on'),
    item('leads', 'Leads', 'off'),
    item('clinical', 'Clinical records', 'off', { available: false, note: 'Not available for front desk' }),
  ],
  additional: [item('export_data', 'Export data')],
  tools: { 'psycho-social-screening': false, 'exercise-library': false, 'posture-tool': false },
  tools_available: { 'psycho-social-screening': false, 'exercise-library': true, 'posture-tool': false },
};

function open() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const user = { id: 'u1', first_name: 'Ravi', last_name: 'Kumar', email: 'r@x.in', role: 'front_desk', is_active: true } as never;
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={qc}>
      <UserAccessSlideOver user={user} onClose={onClose} />
    </QueryClientProvider>,
  );
  return onClose;
}

describe('UserAccessSlideOver', () => {
  beforeEach(() => {
    get.mockImplementation(async (url: string) =>
      url.endsWith('/standard')
        ? ({ data: { data: { changes: [{ label: 'Leads', before: 'off', after: 'on' }] } } } as never)
        : ({ data: { data: response } } as never),
    );
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('shows areas without any capability key and sends only what was switched', async () => {
    put.mockResolvedValue({ data: { data: response } } as never);
    const onClose = open();
    await screen.findByLabelText(/^Leads/);
    expect(screen.getByText('Not available for front desk')).toBeTruthy();
    expect((screen.getByLabelText(/Clinical records/) as HTMLInputElement).disabled).toBe(true);
    expect(document.body.textContent).not.toMatch(/[a-z]+\.(view|edit|delete|export)\b/);
    fireEvent.click(screen.getByLabelText(/^Leads/));
    expect(screen.getByTestId('access-summary').textContent).toContain('Ravi Kumar (Front Desk) can: Patients, Leads');
    fireEvent.click(screen.getByRole('button', { name: 'Save access' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(put).toHaveBeenCalledWith('/users/u1/access', { access: { leads: true } });
  });

  it('shows what the standard access would change before applying it', async () => {
    post.mockResolvedValue({ data: { data: response } } as never);
    open();
    fireEvent.click(await screen.findByRole('button', { name: 'Apply standard access for Front Desk' }));
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm changes' }));
    await waitFor(() => expect(post).toHaveBeenCalledWith('/users/u1/access/standard'));
  });

  it("keeps the panel open with the server's reason", async () => {
    put.mockRejectedValue(new Error('At least one admin needs to be able to manage staff and access.'));
    const onClose = open();
    fireEvent.click(await screen.findByLabelText(/^Leads/));
    fireEvent.click(screen.getByRole('button', { name: 'Save access' }));
    expect((await screen.findByRole('alert')).textContent).toContain('At least one admin');
    expect(onClose).not.toHaveBeenCalled();
  });
});
