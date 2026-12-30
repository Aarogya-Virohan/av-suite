import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import PatientsPage from '../../app/(dashboard)/patients/page';
import RecycleBinPage from '../../app/(dashboard)/recycle-bin/page';
import { DocumentsTab } from './components/DocumentsTab';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn() }, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('../../components/layout/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
let query = '';
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => '/patients',
  useSearchParams: () => new URLSearchParams(query),
}));

const get = vi.mocked(apiClient.get);
const original = useAuthStore.getState();
const ALL = Object.fromEntries(['patients.view', 'documents.view', 'documents.upload', 'recyclebin.view', 'recyclebin.restore', 'users.view'].map((k) => [k, 'all']));
const wrap = (node: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>{node}</QueryClientProvider>);
/** Answers by path; a page of `rows` for lists read with offset and limit. */
const serve = (paths: Record<string, unknown | (() => unknown)>) =>
  get.mockImplementation(async (url: string, config?: { params?: unknown }) => {
    const hit = paths[url];
    if (hit === undefined) throw new Error(`down: ${url}`);
    if (Array.isArray(hit)) {
      const { offset = 0, limit = 100 } = (config?.params ?? {}) as Record<string, number>;
      return { data: { items: hit.slice(offset, offset + limit), total: hit.length } } as never;
    }
    return { data: hit } as never;
  });

beforeEach(() => {
  query = '';
  useAuthStore.setState({ role: 'admin' as never, isAuthenticated: true, capabilities: ALL as never });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useAuthStore.setState({ role: original.role, isAuthenticated: original.isAuthenticated, capabilities: original.capabilities });
});

const people = { data: [{ id: 'p1', first_name: 'Asha', last_name: 'Rao', phone: '+919812300001', status: 'active', display_number: 1 }], meta: { total: 1 } };
const doc = (n: number) => ({ id: `d${n}`, label: `Doc ${n}`, category: 'other', file_type: 'application/pdf', file_size: 1, created_at: '2026-12-06T05:00:00Z', can_open: true });

describe('Patients page', () => {
  it('a failed load is an error with Try again, not an empty list', async () => {
    serve({ '/appointments/therapists': [] });
    wrap(<PatientsPage />);
    expect((await screen.findByRole('alert')).textContent).toContain('Could not load patients.');
    expect(screen.queryByText('No patients found.')).toBeNull();
    serve({ '/patients': people });
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Asha Rao')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('says empty only after a successful answer', async () => {
    serve({ '/patients': { data: [], meta: { total: 0 } } });
    wrap(<PatientsPage />);
    expect(await screen.findByText('No patients found.')).toBeTruthy();
  });

  it('asks for the newest first, and a chosen order wins', async () => {
    serve({ '/patients': people });
    wrap(<PatientsPage />);
    await screen.findByText('Asha Rao');
    const asked = () => get.mock.calls.filter(([u]) => u === '/patients').at(-1)![1] as { params: object };
    expect(asked().params).toMatchObject({ sort: 'created', order: 'desc', page: 1 });
    cleanup();
    query = 'sort=display_number';
    wrap(<PatientsPage />);
    await screen.findByText('Asha Rao');
    expect(asked().params).toMatchObject({ sort: 'display_number', order: 'asc' });
  });

  it('shows the therapist filter only with names in it', async () => {
    serve({ '/patients': people });
    wrap(<PatientsPage />);
    await screen.findByText('Asha Rao');
    expect(screen.queryByLabelText('Therapist')).toBeNull();
    cleanup();
    get.mockImplementation(async (url: string) => ({ data: url === '/patients' ? people : [{ id: 't1', name: 'Dr. Mehta' }] }) as never);
    wrap(<PatientsPage />);
    expect(await screen.findByLabelText('Therapist')).toBeTruthy();
  });
});

describe('Documents tab', () => {
  it('a failed load is an error with Try again', async () => {
    serve({});
    wrap(<DocumentsTab patientId="p1" />);
    expect((await screen.findByRole('alert')).textContent).toContain('Could not load documents.');
    expect(screen.queryByText('No documents uploaded for this patient.')).toBeNull();
    serve({ '/patients/p1/documents': [doc(1)] });
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Doc 1')).toBeTruthy();
  });

  it('a clinic without documents reads why, and is not told to try again', async () => {
    get.mockRejectedValue({ message: "You don't have access to this.", response: { status: 403, data: { detail: 'Documents are not switched on for this clinic.' } } });
    wrap(<DocumentsTab patientId="p1" />);
    expect((await screen.findByRole('alert')).textContent).toBe('Documents are not switched on for this clinic.');
  });

  it('shows more than one page of the API', async () => {
    serve({ '/patients/p1/documents': Array.from({ length: 620 }, (_, i) => doc(i + 1)) });
    wrap(<DocumentsTab patientId="p1" />);
    expect(await screen.findByText('Doc 620')).toBeTruthy();
    expect(screen.getAllByTestId('document-row')).toHaveLength(620);
  });
});

describe('Recycle Bin', () => {
  const gone = (n: number) => ({ id: `g${n}`, title: `Gone ${n}`, resource_type: 'patient', deleted_at: '2026-12-30T12:30:00Z', deleted_by: 'u1' });

  it('reads every page, in plain words and India time', async () => {
    serve({ '/recycle-bin': Array.from({ length: 501 }, (_, i) => gone(i + 1)), '/users': { data: [] } });
    wrap(<RecycleBinPage />);
    expect(await screen.findByText('Gone 1')).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText('Search deleted records...'), { target: { value: 'Gone 501' } });
    expect(await screen.findByText('Gone 501')).toBeTruthy();
    expect(screen.getAllByText('30 Dec 2026, 06:00 PM').length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toMatch(/soft-deleted/i);
    expect((await screen.findAllByText('Former user')).length).toBeGreaterThan(0);
  });

  it('a failed load has Try again; a failed list of users calls nobody a former user', async () => {
    serve({});
    wrap(<RecycleBinPage />);
    expect((await screen.findByRole('alert')).textContent).toContain('Could not load the Recycle Bin.');
    serve({ '/recycle-bin': [gone(1)] });
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Gone 1')).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(screen.queryByText('Former user')).toBeNull();
  });
});
