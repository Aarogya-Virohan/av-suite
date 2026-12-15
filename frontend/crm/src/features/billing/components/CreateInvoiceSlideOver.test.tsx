import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CreateInvoiceSlideOver } from './CreateInvoiceSlideOver';
import { useAuthStore } from '../../../store';

vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), usePathname: () => '/billing' }));
vi.mock('../../../lib/api-client', () => ({ apiClient: { get: vi.fn(async () => ({ data: { data: [], items: [] } })), post: vi.fn() } }));

afterEach(cleanup);

describe('Create invoice form', () => {
  it('the item description placeholder is just "Item description"', () => {
    useAuthStore.setState({ isAuthenticated: true, capabilities: { 'invoices.create': 'all', 'patients.view': 'all' } });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <CreateInvoiceSlideOver isOpen onClose={() => {}} />
      </QueryClientProvider>,
    );
    const field = screen.getByRole('textbox', { name: 'Item 1 description' });
    expect(field.getAttribute('placeholder')).toBe('Item description');
  });
});
