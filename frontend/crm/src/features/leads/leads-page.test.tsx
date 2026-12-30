import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import LeadsPage from '../../app/(dashboard)/leads/page';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';

const { toastError, toastSuccess } = vi.hoisted(() => ({ toastError: vi.fn(), toastSuccess: vi.fn() }));
vi.mock('sonner', () => ({ toast: { error: toastError, success: toastSuccess, info: vi.fn() } }));
vi.mock('../../components/layout/AppShell', () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => '/leads',
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock('../../lib/api-client', async (original) => ({
  ...(await original<typeof import('../../lib/api-client')>()),
  apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn() },
}));

const get = vi.mocked(apiClient.get);
const post = vi.mocked(apiClient.post);
const patch = vi.mocked(apiClient.patch);

const LEAD = {
  id: 'l1', clinic_id: 'c', name: 'Amit (knee pain)', phone: '+919811111111', email: 'amit@example.in', source: 'referral',
  stage: 'new', notes: 'Calls after 6 pm', lost_reason: null, lost_remark: null, assigned_to: 'u1', converted_patient_id: null,
  created_at: '2026-12-29T20:00:00Z', updated_at: '2026-12-30T05:00:00.123456Z',
};
const DONE = { ...LEAD, id: 'l2', name: 'Ritu Sharma', stage: 'converted', converted_patient_id: 'p9' };
const ALL = { 'leads.view': 'all', 'leads.create': 'all', 'leads.edit': 'all', 'leads.convert': 'all', 'patients.view': 'all' };

let leads: (typeof LEAD)[];
let therapists: { id: string; name: string; role: string }[];
let patients: Record<string, unknown>[];
let failLeads: boolean;

function show(capabilities: Record<string, string> = ALL) {
  useAuthStore.setState({ capabilities, isAuthenticated: true, role: 'front_desk' });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <LeadsPage />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(console, 'error').mockImplementation(() => {});
  leads = [LEAD, DONE] as (typeof LEAD)[];
  therapists = [{ id: 'u1', name: 'Dr. Asha Rao', role: 'therapist' }];
  patients = [];
  failLeads = false;
  get.mockImplementation(async (url: string) => {
    if (url === '/leads') {
      if (failLeads) throw new Error('500');
      return { data: { items: leads, total: leads.length } } as never;
    }
    if (url.startsWith('/leads/')) return { data: leads.find((l) => url.endsWith(l.id)) } as never;
    if (url === '/appointments/therapists') return { data: therapists } as never;
    if (url === '/patients') return { data: { data: patients, meta: { total: patients.length } } } as never;
    return { data: { data: [] } } as never;
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const dialog = () => within(screen.getByRole('dialog'));
async function open(name = LEAD.name) {
  fireEvent.click(await screen.findByRole('button', { name }));
  return dialog();
}
async function convertWindow() {
  fireEvent.click(await screen.findByRole('button', { name: 'Convert' }));
  return dialog();
}
const type = (label: string | RegExp, value: string) => fireEvent.change(dialog().getByLabelText(label), { target: { value } });

describe('a load error is not an empty list (BT-B9.leads)', () => {
  it('list and board say so; Try again brings the leads', async () => {
    failLeads = true;
    show();
    expect(await screen.findByText('Could not load leads.')).toBeTruthy();
    expect(screen.queryByText(/No leads found/)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Kanban' }));
    expect(await screen.findByText('Could not load leads.')).toBeTruthy();
    expect(screen.queryByText('No leads in this stage')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'List' }));
    failLeads = false;
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(LEAD.name)).toBeTruthy();
  });

  it('a really empty list still says that', async () => {
    leads = [];
    show();
    expect(await screen.findByText(/No leads found/)).toBeTruthy();
  });
});

describe('"Assigned to" filter (LIVE-D18.leads)', () => {
  it('is there with names and gone without', async () => {
    show();
    expect(await screen.findByLabelText('Assigned to')).toBeTruthy();
    cleanup();
    therapists = [];
    show();
    await screen.findByText(LEAD.name);
    expect(screen.queryByLabelText('Assigned to')).toBeNull();
  });
});

describe('a lead can be opened and edited (LIVE-C1)', () => {
  it('shows everything that is saved', async () => {
    show();
    const d = await open();
    for (const text of ['Calls after 6 pm', 'amit@example.in', 'Referral', 'Dr. Asha Rao', '30 Dec 2026']) expect(d.getByText(text)).toBeTruthy();
  });

  it('sends only what was changed, and the version it was changed on', async () => {
    patch.mockResolvedValue({ data: { ...LEAD, notes: 'New note' } } as never);
    show();
    fireEvent.click((await open()).getByRole('button', { name: 'Edit' }));
    type('Notes', 'New note');
    fireEvent.click(dialog().getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith('/leads/l1', { notes: 'New note', expected_updated_at: LEAD.updated_at }));
    await waitFor(() => expect(screen.queryByText('Edit lead')).toBeNull());
  });

  it('nothing changed: nothing is sent', async () => {
    show();
    fireEvent.click((await open()).getByRole('button', { name: 'Edit' }));
    fireEvent.click(dialog().getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(screen.queryByText('Edit lead')).toBeNull());
    expect(patch).not.toHaveBeenCalled();
  });

  it('changed elsewhere: says so and keeps the typed text', async () => {
    const message = 'Someone else changed this in the meantime. Reload to see the new version.';
    patch.mockRejectedValue(Object.assign(new Error(message), { apiErrorCode: 'CHANGED_ELSEWHERE' }));
    show();
    fireEvent.click((await open()).getByRole('button', { name: 'Edit' }));
    type('Notes', 'My long text');
    fireEvent.click(dialog().getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText(message)).toBeTruthy();
    expect((dialog().getByLabelText('Notes') as HTMLTextAreaElement).value).toBe('My long text');
    fireEvent.click(dialog().getByRole('button', { name: 'Show the new version' }));
    await waitFor(() => expect(screen.queryByText('Edit lead')).toBeNull());
  });

  it('an old lead with a number of today not valid can still get a note', async () => {
    leads = [{ ...LEAD, phone: '14416', name: '  ', email: 'no mail' }];
    patch.mockResolvedValue({ data: leads[0] } as never);
    show();
    const row = (await screen.findAllByRole('row'))[1];
    fireEvent.click(within(row).getAllByRole('button')[0]);
    fireEvent.click(dialog().getByRole('button', { name: 'Edit' }));
    type('Notes', 'x');
    fireEvent.click(dialog().getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith('/leads/l1', { notes: 'x', expected_updated_at: LEAD.updated_at }));
  });

  it('a converted lead is read only and leads to the patient', async () => {
    show();
    const d = await open(DONE.name);
    expect(d.queryByRole('button', { name: 'Edit' })).toBeNull();
    expect(d.getByRole('link', { name: 'Open patient' }).getAttribute('href')).toBe('/patients/p9');
  });

  it('no link and no buttons without the rights', async () => {
    show({ 'leads.view': 'all' });
    const d = await open(DONE.name);
    expect(d.queryByRole('link')).toBeNull();
    fireEvent.click(d.getByText('Close'));
    expect((await open()).queryByRole('button', { name: /Edit|Convert/ })).toBeNull();
  });
});

describe('convert', () => {
  it('shows the name and lets it be corrected before anything is sent (BT-C2.convert)', async () => {
    post.mockResolvedValue({ data: { lead: LEAD, patient_id: 'p1' } } as never);
    show();
    const d = await convertWindow();
    expect((d.getByLabelText('First name *') as HTMLInputElement).value).toBe('Amit');
    expect((d.getByLabelText('Last name') as HTMLInputElement).value).toBe('(knee pain)');
    expect(d.getByText('Use English letters for the name')).toBeTruthy();
    type('Age (years)', '40');
    const save = d.getByRole('button', { name: 'Convert to patient' });
    fireEvent.click(save);
    expect(post).not.toHaveBeenCalled();
    type('Last name', '');
    fireEvent.click(save);
    fireEvent.click(save); // double click
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post).toHaveBeenCalledWith('/leads/l1/convert', { first_name: 'Amit', last_name: '', age: 40 });
  });

  it('shows what the lead holds (LIVE-B3)', async () => {
    show();
    const d = await convertWindow();
    for (const text of ['Referral', 'amit@example.in', 'Calls after 6 pm']) expect(d.getByText(text)).toBeTruthy();
  });

  it('a phone that a patient has already is a hint, not a block (LIVE-B6.convert)', async () => {
    patients = [
      { id: 'p1', first_name: 'Asha', last_name: 'Rao', phone: '+919811111111', display_number: 12 },
      { id: 'p2', first_name: 'Other', last_name: 'Person', phone: '+9198111111119', display_number: 13 },
    ];
    show();
    const d = await convertWindow();
    expect((await d.findByRole('link', { name: 'Asha Rao' })).getAttribute('href')).toBe('/patients/p1');
    expect(d.queryByText('Other Person')).toBeNull();
    expect((d.getByRole('button', { name: 'Convert anyway' }) as HTMLButtonElement).disabled).toBe(false);
  });

  it('does not ask for patients without the right to see them', async () => {
    show({ ...ALL, 'patients.view': 'none' });
    await convertWindow();
    expect(get).not.toHaveBeenCalledWith('/patients', expect.anything());
  });

  it('converted by somebody else: plain words, then the lead with its patient (BT-D6.convert)', async () => {
    post.mockImplementation(async () => {
      leads = [{ ...LEAD, stage: 'converted', converted_patient_id: 'p7' as never }];
      throw Object.assign(new Error('Amit is already a patient.'), { apiErrorCode: 'LEAD_ALREADY_CONVERTED' });
    });
    show();
    await convertWindow();
    type('Last name', '');
    type('Age (years)', '40');
    fireEvent.click(dialog().getByRole('button', { name: 'Convert to patient' }));
    expect((await screen.findByRole('link', { name: 'Open patient' })).getAttribute('href')).toBe('/patients/p7');
    expect(toastError).toHaveBeenCalledWith('Amit is already a patient.');
  });
});

it('a name of spaces is refused with plain words (LIVE-D6)', async () => {
  show();
  await screen.findByText(LEAD.name);
  fireEvent.click(screen.getByRole('button', { name: 'Add lead' }));
  type('Lead Name *', '   ');
  fireEvent.click(dialog().getByRole('button', { name: 'Save Lead' }));
  expect(await screen.findByText('Enter a name')).toBeTruthy();
  expect(post).not.toHaveBeenCalled();
});
