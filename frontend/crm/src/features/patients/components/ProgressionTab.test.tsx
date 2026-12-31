import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../../lib/api-client';
import { useAuthStore } from '../../../store';
import { ProgressionTab } from './ProgressionTab';
import { TreatmentsTab } from './TreatmentsTab';

vi.mock('../../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() }, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const get = vi.mocked(apiClient.get);
const wrap = (node: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const rows: Record<string, unknown[]> = {};

beforeEach(() => {
  rows['/treatments'] = [];
  rows['/assessments'] = [];
  get.mockImplementation(async (url, config) => {
    const { offset, limit } = config!.params as { offset: number; limit: number };
    return { data: { items: rows[url].slice(offset, offset + limit), total: rows[url].length } } as never;
  });
  useAuthStore.setState({ userId: 'u', role: 'therapist' as never, capabilities: { 'treatments.view': 'all', 'treatments.create': 'all', 'assessments.view': 'all' } });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const card = (label: string) => screen.getByText(label).closest('.p-5')!.textContent;

it('shows the pain of two SOAP notes: 6, then 3 (LIVE-B9)', async () => {
  rows['/assessments'] = [
    { id: 'b', created_at: '2026-12-30T06:00:00Z', finalized: true, is_reassessment: true, form_data: { pain_vas: 3 } },
    { id: 'a', created_at: '2026-12-30T05:00:00Z', finalized: false, is_reassessment: false, form_data: { pain_vas: 6 } },
  ];
  wrap(<ProgressionTab patientId="p1" />);
  await screen.findByText('Initial pain');
  expect(card('Initial pain')).toContain('6/10');
  expect(card('Initial pain')).toContain('SOAP note, draft');
  expect(card('Current pain')).toContain('3/10');
  expect(card('Pain change')).toContain('Improved by 3');
});

it('takes the first pain value from beyond the first page (BT-B12)', async () => {
  rows['/treatments'] = Array.from({ length: 620 }, (_, i) => ({
    id: `s${i}`, treatment_date: new Date(Date.UTC(2026, 11, 30) - i * 86_400_000).toISOString(), pain_score: i === 619 ? 9 : 2,
  }));
  wrap(<ProgressionTab patientId="p1" />);
  await screen.findByText('Initial pain');
  expect(card('Initial pain')).toContain('9/10');
  expect(card('Sessions')).toContain('620');
});

it('shows no numbers when one of the two lists did not load', async () => {
  rows['/treatments'] = [{ id: 's', treatment_date: '2026-12-30T06:00:00Z', pain_score: 4 }];
  const ok = get.getMockImplementation()!;
  get.mockImplementation(async (url, config) => { if (url === '/assessments') throw new Error('x'); return ok(url, config); });
  wrap(<ProgressionTab patientId="p1" />);
  expect(await screen.findByText('Could not load progression.')).toBeTruthy();
  expect(screen.queryByText('Initial pain')).toBeNull();
  get.mockImplementation(ok);
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByText('Initial pain')).toBeTruthy();
});

it('does not ask for SOAP notes without access, and says so', async () => {
  useAuthStore.setState({ capabilities: { 'treatments.view': 'all', 'assessments.view': 'none' } });
  wrap(<ProgressionTab patientId="p1" />);
  expect(await screen.findAllByText('Ask your admin for access to SOAP notes.')).toHaveLength(2);
  expect(get.mock.calls.map(([url]) => url)).toEqual(['/treatments']);
});

it('a failed load of the sessions is not "nothing logged yet"', async () => {
  get.mockRejectedValue(new Error('x'));
  wrap(<TreatmentsTab patientId="p1" />);
  expect(await screen.findByText('Could not load treatment sessions.')).toBeTruthy();
  expect(screen.queryByText(/No treatment sessions logged yet/)).toBeNull();
});

it('a session with only spaces is not sent (BT-D10)', async () => {
  wrap(<TreatmentsTab patientId="p1" />);
  fireEvent.click(await screen.findByRole('button', { name: 'New Session' }));
  fireEvent.change(screen.getByLabelText('Treatment Details *'), { target: { value: '   ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save Session' }));
  expect(await screen.findByText('Write what was done in this session.')).toBeTruthy();
  expect(apiClient.post).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('Treatment Details *'), { target: { value: ' IFT ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save Session' }));
  await waitFor(() => expect(apiClient.post).toHaveBeenCalled());
  expect(vi.mocked(apiClient.post).mock.calls[0][1]).toMatchObject({ treatment: 'IFT' });
});
