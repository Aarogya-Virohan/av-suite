import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import DashboardPage from '../../app/(dashboard)/dashboard/page';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { cardTable } from '../../components/ui/card-table';

vi.mock('../../components/layout/AppShell', () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn() }) }));
vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn() } }));

const mockedGet = vi.mocked(apiClient.get);

const soon = new Date(Date.now() + 3 * 3600_000).toISOString();
const appointment = {
  id: 'a1',
  scheduled_at: soon,
  duration_minutes: 45,
  status: 'scheduled',
  patient_name: 'Ritu Sharma',
  therapist_name: 'Dr. Asha Rao',
};

beforeEach(() => {
  vi.clearAllMocks();
  useAuthStore.setState({ capabilities: { 'appointments.view': 'all' }, isAuthenticated: true });
  mockedGet.mockImplementation(async (url: string) =>
    (url === '/marketplace/installed'
      ? { data: { data: [{ product_key: 'crm', status: 'enabled', is_effective: true }] } }
      : url === '/appointments'
        ? { data: { items: [appointment], total: 1 } }
        : { data: { data: [] } }) as never,
  );
});
afterEach(cleanup);

describe('Dashboard appointments table (cards below md)', () => {
  it('uses the shared card-table classes and labels every cell with its column', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <DashboardPage />
      </QueryClientProvider>,
    );
    const name = await screen.findByText('Ritu Sharma');
    const table = name.closest('table')!;
    expect(table.getAttribute('role')).toBe('table');
    expect(table.className).toContain(cardTable.table);
    expect(table.querySelector('thead')!.className).toContain(cardTable.thead);
    expect(table.querySelector('tbody')!.className).toContain(cardTable.tbody);

    const row = within(table).getAllByRole('row')[1];
    expect(row.className).toContain(cardTable.row);
    const cells = within(row).getAllByRole('cell');
    expect(cells.map((c) => c.getAttribute('data-label'))).toEqual(['Time', 'Patient', 'Therapist', 'Status']);
    for (const c of cells) {
      expect(c.className).toContain(cardTable.cell);
      expect(c.className).toContain(cardTable.cellLabel);
    }
    // nothing is lost: the same content, one row
    expect(within(row).getByText('Dr. Asha Rao')).toBeTruthy();
    expect(within(row).getByText('Scheduled')).toBeTruthy();
    expect(within(row).getByText(/45 min/)).toBeTruthy();
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Time', 'Patient', 'Therapist', 'Status']);
  });
});
