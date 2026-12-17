import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { SidebarNavigation } from './SidebarNavigation';
import { useAuthStore, useUiStore } from '../../store';

vi.mock('next/navigation', () => ({ usePathname: () => '/patients', useRouter: () => ({ replace: vi.fn() }) }));
vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));
vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(async () => ({ data: { data: [] } })) } }));

beforeEach(() => {
  useAuthStore.setState({
    isAuthenticated: true,
    role: 'admin',
    capabilities: { 'patients.view': 'all', 'appointments.view': 'all', 'settings.view': 'all' },
  });
  useUiStore.setState({ isSidebarOpen: true });
});
afterEach(cleanup);

describe('Sidebar drawer on a phone', () => {
  it('the close button and every row are at least 40 px tall below md', () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <SidebarNavigation />
      </QueryClientProvider>,
    );
    const close = screen.getByRole('button', { name: 'Toggle Sidebar' });
    expect(close.className).toContain('max-md:min-h-10');
    expect(close.className).toContain('max-md:min-w-10');

    const rows = screen.getAllByRole('link');
    expect(rows.length).toBeGreaterThan(2);
    for (const row of rows) expect(row.className, row.textContent ?? '').toContain('max-md:min-h-10');
    // the tool rows (open or locked) follow the same rule
    for (const tool of document.querySelectorAll('[data-tool]')) expect(tool.className).toContain('max-md:min-h-10');
  });
});
