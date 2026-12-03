import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuditLogPanel } from './AuditLogPanel';

const query = vi.fn();
const replace = vi.fn();
let search = '';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace }),
  usePathname: () => '/settings',
  useSearchParams: () => new URLSearchParams(search),
}));
vi.mock('../api', () => ({ useAuditLogs: (...args: unknown[]) => query(...args) }));

const row = {
  id: 'a1', clinic_id: 'c', user_id: 'u', entity_id: '4f0c2f6e-9a4b-4f55-9d6e-1b1f3a2c7d10',
  action: 'void', entity_type: 'payment', created_at: '2026-12-03T08:10:00Z',
  details: { reason: 'Entered twice', amount: '100.00', invoice_paid_amount: ['100.00', '0.00'] },
  context: { actor: 'Admin2 User', record: 'RCP-2627-000004', target: 'INV-2627-000012', names: {} },
};

beforeEach(() => {
  search = '';
  replace.mockClear();
  query.mockReset();
  query.mockReturnValue({ data: { data: [row], meta: { total: 1 } }, isLoading: false, isError: false });
});
afterEach(cleanup);

describe('Settings > Audit Log', () => {
  it('asks for key actions by default and for everything when the switch is on', () => {
    render(<AuditLogPanel userId="u" />);
    expect(query.mock.calls.at(-1)?.[5]).toBe('key');
    fireEvent.click(screen.getByRole('switch', { name: 'Show all activity' }));
    expect(replace).toHaveBeenCalledWith('/settings?audit_all=1', { scroll: false });
    cleanup();
    search = 'audit_all=1&audit_mine=1';
    render(<AuditLogPanel userId="u" />);
    expect(query.mock.calls.at(-1)?.[5]).toBe('all');
    expect(query.mock.calls.at(-1)?.[2]).toBe('u');
  });

  it('has no payload viewer, ids or entry count, and expands to plain before and after', () => {
    const { container } = render(<AuditLogPanel userId="u" />);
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
});
