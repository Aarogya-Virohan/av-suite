import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuthStore } from '../../../store';
import { AuditLogPanel } from './AuditLogPanel';

type Params = Record<string, unknown>;
const api = vi.hoisted(() => ({ get: vi.fn() }));
const address = vi.hoisted(() => ({ search: '', listeners: new Set<() => void>() }));
const go = (search: string) => {
  address.search = search;
  address.listeners.forEach((run) => run());
};

vi.mock('../../../lib/api-client', () => ({ apiClient: api }));
vi.mock('next/navigation', async () => {
  const { useSyncExternalStore } = await import('react');
  return {
    useRouter: () => ({ replace: (url: string) => go(url.split('?')[1] ?? '') }),
    usePathname: () => '/settings',
    useSearchParams: () =>
      new URLSearchParams(
        useSyncExternalStore(
          (run) => (address.listeners.add(run), () => address.listeners.delete(run)),
          () => address.search,
        ),
      ),
  };
});

const ME = '11111111-1111-4111-8111-111111111111';
const LEFT = '22222222-2222-4222-8222-222222222222';
const ASHA = '33333333-3333-4333-8333-333333333333';
const RIYA = '44444444-4444-4444-8444-444444444444';

const row = {
  id: 'a1', clinic_id: 'c', user_id: ME, entity_id: '4f0c2f6e-9a4b-4f55-9d6e-1b1f3a2c7d10',
  action: 'void', entity_type: 'payment', created_at: '2026-12-03T08:10:00Z',
  details: { reason: 'Entered twice', amount: '100.00', invoice_paid_amount: ['100.00', '0.00'] },
  context: { actor: 'Admin2 User', record: 'RCP-2627-000004', target: 'INV-2627-000012', names: {} },
};
const PEOPLE = [
  { id: ASHA, name: 'Asha Rao', is_member: true },
  { id: LEFT, name: 'Gone Member', is_member: false },
  { id: ME, name: 'Admin2 User', is_member: true },
];

let logs: (params: Params) => Promise<unknown>;
let people: () => Promise<unknown>;
const answer = (rows: unknown[], meta: Params = {}) => ({ data: { data: rows, meta: { total: rows.length, ...meta } } });
const asked = () => api.get.mock.calls.filter(([url]) => url === '/audit').map(([, config]) => config.params as Params);
const last = () => asked().at(-1)!;

beforeEach(() => {
  address.search = '';
  logs = async () => answer([row]);
  people = async () => ({ data: { data: PEOPLE } });
  api.get.mockReset().mockImplementation(async (url: string, config: { params?: Params } = {}) => {
    if (url === '/audit') return logs(config.params!);
    if (url === '/audit/people') return people();
    if (url === '/patients') return { data: { data: [{ id: RIYA, first_name: 'Riya', last_name: 'Sharma', display_number: 7 }], meta: { total: 1 } } };
    throw new Error(`not expected: ${url}`);
  });
  useAuthStore.setState({
    role: 'admin',
    capabilities: { 'audit.view': 'all', 'patients.view': 'all', 'screening.view': 'all' },
    clinic: { id: 'c', name: 'Asha Spine Care', code: 'ASC', branding_logo_url: null, branding_color: null },
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuditLogPanel userId={ME} />
    </QueryClientProvider>,
  );
const select = (name: string) => screen.getByRole('combobox', { name }) as HTMLSelectElement;
const choices = (name: string) => within(select(name)).getAllByRole('option').map((o) => o.textContent);
const choose = (name: string, value: string) => fireEvent.change(select(name), { target: { value } });
const rowShown = () => screen.findByText(/voided receipt/);

describe('Settings > Audit Log', () => {
  it('opens on everything, without the switch, the scope buttons and the sort control', async () => {
    const { container } = show();
    await rowShown();
    expect(asked()).toEqual([{ offset: 0, limit: 50, include_opened: false }]);
    expect(screen.queryByRole('switch')).toBeNull();
    expect(screen.queryByRole('combobox', { name: 'Sort by' })).toBeNull();
    expect(container.textContent).not.toMatch(/Show all activity|Only my actions|All users/);
    expect(container.textContent).toContain('Times are in India time. To see who only opened a record, choose Opened records.');
  });

  it('has no payload viewer, ids or entry count, and expands to plain before and after', async () => {
    const { container } = show();
    await rowShown();
    expect(container.textContent).toContain('Admin2 User voided receipt RCP-2627-000004 (₹100.00) on invoice INV-2627-000012 · 3 Dec');
    expect(container.textContent).not.toMatch(/payload|entries|4f0c2f6e/i);
    expect(screen.queryByText('Entered twice')).toBeNull();
    const more = screen.getByRole('button', { name: 'Show details' });
    fireEvent.click(more);
    expect(more.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByText('Entered twice')).toBeTruthy();
    expect(screen.getByText('Paid on the invoice')).toBeTruthy();
    expect(container.textContent).not.toContain('{');
  });

  it('lists Me once, the others by name and marks who left', async () => {
    show();
    await waitFor(() => expect(choices('Who')).toEqual(['Everyone', 'Me', 'Asha Rao', 'Gone Member (left)']));
    choose('Who', ME);
    expect(address.search).toBe(`audit_who=${ME}`);
    await waitFor(() => expect(last().user_id).toBe(ME));
  });

  it('offers Everyone and Me when only the people list fails, and keeps a chosen person', async () => {
    people = async () => Promise.reject(new Error('no'));
    show();
    await rowShown();
    expect(choices('Who')).toEqual(['Everyone', 'Me']);
    act(() => go(`audit_who=${LEFT}`));
    expect(select('Who').selectedOptions[0].textContent).toBe('Chosen person');
    await waitFor(() => expect(last().user_id).toBe(LEFT));
  });

  it('asks for India days and keeps the choice, not the dates, in the address', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-30T19:00:00Z') }); // 31 Dec, 00:30 in India
    show();
    expect(choices('When')).toEqual(['All time', 'Today', 'Last 7 days', 'Last 30 days', 'Choose dates']);
    for (const [value, start] of [['today', '2026-12-30'], ['7d', '2026-12-24'], ['30d', '2026-12-01']]) {
      choose('When', value);
      expect(address.search).toBe(`audit_when=${value}`);
      await waitFor(() => expect(last().start_date).toBe(`${start}T18:30:00.000Z`));
      expect(last().end_date).toBe('2026-12-31T18:29:59.999999Z');
    }
    expect(screen.queryByLabelText('Date from')).toBeNull();
    choose('When', 'dates');
    fireEvent.change(screen.getByLabelText('Date from'), { target: { value: '2026-12-03' } });
    fireEvent.change(screen.getByLabelText('Date to'), { target: { value: '2026-12-03' } });
    expect(address.search).toBe('audit_when=dates&audit_from=2026-12-03&audit_to=2026-12-03');
    await waitFor(() => expect(last().end_date).toBe('2026-12-03T18:29:59.999999Z'));
    expect(last().start_date).toBe('2026-12-02T18:30:00.000Z');
    choose('When', '');
    expect(address.search).toBe('');
  });

  it('offers Screening only with the screening right, and does not read it from the address without', async () => {
    address.search = 'audit_what=screening';
    show();
    await rowShown();
    expect(last().area).toBe('screening');
    expect(choices('What')).toEqual([
      'Everything', 'Patients', 'Visits', 'Leads', 'Billing', 'Clinical notes and prescriptions', 'Screening',
      'Staff and access', 'Clinic settings', 'Downloads', 'Opened records',
    ]);
    cleanup();
    useAuthStore.setState({ capabilities: { 'audit.view': 'all', 'patients.view': 'all' } });
    show();
    await rowShown();
    expect(last().area).toBeUndefined();
    expect(select('What').value).toBe('');
    expect(choices('What')).not.toContain('Screening');
  });

  it('goes back to page 1 when a filter changes', async () => {
    address.search = 'tab=audit&audit_page=3';
    logs = async () => answer([row], { total: 400 });
    show();
    await rowShown();
    expect(last().offset).toBe(100);
    choose('What', 'billing');
    expect(address.search).toBe('tab=audit&audit_what=billing');
    await waitFor(() => expect(last()).toEqual({ offset: 0, limit: 50, include_opened: false, area: 'billing' }));
  });

  it('never shows the rows of an older filter, while loading or when they come late', async () => {
    const waiting: Record<string, (value: unknown) => void> = {};
    logs = (params) => new Promise((resolve) => (waiting[String(params.area)] = resolve));
    show();
    await waitFor(() => expect(waiting.undefined).toBeTruthy());
    await act(async () => waiting.undefined(answer([row])));
    await rowShown();
    choose('What', 'billing');
    expect(screen.queryByText(/voided receipt/)).toBeNull();
    expect(screen.getByText('Loading records...')).toBeTruthy();
    choose('What', 'staff');
    await waitFor(() => expect(waiting.staff).toBeTruthy());
    await act(async () => waiting.staff(answer([])));
    await screen.findByText('Nothing found for these filters.');
    await act(async () => waiting.billing(answer([row])));
    expect(screen.queryByText(/voided receipt/)).toBeNull();
  });

  it('names the patient from the answer after a reload and never opens the record', async () => {
    address.search = `audit_patient=${RIYA}`;
    logs = async () => answer([], { patient: 'Riya Sharma (ASC-000007)' });
    show();
    await screen.findByRole('button', { name: 'Patient Riya Sharma (ASC-000007)' });
    expect(last().patient_id).toBe(RIYA);
    // Still named while another filter loads.
    logs = () => new Promise(() => {});
    choose('What', 'billing');
    expect(screen.getByRole('button', { name: 'Patient Riya Sharma (ASC-000007)' })).toBeTruthy();
    expect(api.get.mock.calls.some(([url]) => String(url).startsWith('/patients/'))).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Clear patient' }));
    expect(address.search).toBe('audit_what=billing');
    expect(screen.getByRole('button', { name: 'Patient All patients' })).toBeTruthy();
  });

  it('picks a patient, and says so when there is no such patient', async () => {
    show();
    fireEvent.click(screen.getByRole('button', { name: 'Patient All patients' }));
    fireEvent.click(await screen.findByRole('option', { name: /Riya Sharma/ }));
    expect(address.search).toBe(`audit_patient=${RIYA}`);
    await waitFor(() => expect(last().patient_id).toBe(RIYA));
    cleanup();
    logs = async () => answer([], { patient: null });
    show();
    await screen.findByRole('button', { name: 'Patient Patient not found' });
  });

  it('has no patient filter without the right to see patients', async () => {
    useAuthStore.setState({ capabilities: { 'audit.view': 'all', 'patients.view': 'none' } });
    address.search = `audit_patient=${RIYA}`;
    show();
    await rowShown();
    expect(screen.queryByText('Patient')).toBeNull();
    expect(last().patient_id).toBeUndefined();
  });

  it('opens old and hand-edited addresses normally', async () => {
    address.search = 'audit_all=1&audit_mine=1&audit_sort=action&audit_order=asc&audit_who=me&audit_when=dates&audit_from=2026-02-31&audit_patient=12345678';
    show();
    await rowShown();
    expect(asked()).toEqual([{ offset: 0, limit: 50, include_opened: false }]);
  });

  it('says nothing is there yet, and offers Try again after an error', async () => {
    logs = async () => answer([]);
    show();
    await screen.findByText('No audit entries yet.');
    cleanup();
    logs = async () => Promise.reject(new Error('no'));
    show();
    expect((await screen.findByRole('alert')).textContent).toBe('Could not load the audit log.');
    logs = async () => answer([row]);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await rowShown();
  });
});
