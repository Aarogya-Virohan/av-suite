import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AddTools } from './AddTools';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import type { UserRole } from '../../types/api';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn() } }));

const get = vi.mocked(apiClient.get);
const PRICES = '/subscriptions/public/tool-prices';
const TODAY = 'Contact AV support to add this tool.';
const product = (product_key: string, name: string, enabled = false) => ({
  product_key,
  name,
  description: '',
  workspace_eligible: true,
  enabled,
});
const price = (id: string, billing_period: string) => ({ id, name: id, billing_period, total_paise: 118000 });

let catalog: unknown[];
let prices: () => Promise<unknown>;
const priceCalls = () => get.mock.calls.filter(([url]) => url === PRICES).length;
const settle = () => new Promise((r) => setTimeout(r, 30));

async function open() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <AddTools enabled />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(document.querySelector('.animate-spin')).toBeNull());
}

beforeEach(() => {
  catalog = [product('posture-tool', 'Posture Analysis'), product('psycho-social-screening', 'Psychosocial Screening')];
  prices = async () => ({ data: { data: [price('posture-tool', 'monthly'), price('posture-tool', 'yearly')], meta: {} } });
  get.mockReset();
  get.mockImplementation(((url: string) =>
    url === PRICES ? prices() : Promise.resolve({ data: { data: catalog } })) as typeof apiClient.get);
  vi.stubEnv('NEXT_PUBLIC_MARKETPLACE_URL', 'https://market.example.com/');
  useAuthStore.setState({ role: 'admin' });
});
afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

describe('Add tools', () => {
  it('a tool on sale links to the marketplace, the other one keeps the text of today, no price', async () => {
    await open();
    const a = await screen.findByRole('link', { name: 'Add on the marketplace' });
    expect(a.getAttribute('href')).toBe('https://market.example.com/#tools');
    expect(a.getAttribute('target')).toBe('_blank');
    expect(a.getAttribute('rel')).toBe('noopener noreferrer');
    expect(a.closest('[data-product]')?.getAttribute('data-product')).toBe('posture-tool');
    expect(screen.getByText(TODAY).closest('[data-product]')?.getAttribute('data-product')).toBe('psycho-social-screening');
    expect(document.body.textContent).not.toMatch(/1180|₹|Rs/);
  });

  it.each<[string, () => Promise<unknown>]>([
    ['empty list', async () => ({ data: { data: [] } })],
    ['error', () => Promise.reject(new Error('x'))],
    ['loading', () => new Promise(() => {})],
  ])('%s: the text of today, asked once', async (_name, answer) => {
    prices = answer;
    await open();
    await settle();
    expect(screen.getAllByText(TODAY)).toHaveLength(2);
    expect(screen.queryByRole('link')).toBeNull();
    expect(priceCalls()).toBe(1);
  });

  it.each(['', 'not an address', 'http://market.example.com'])('address "%s": no new request', async (value) => {
    vi.stubEnv('NEXT_PUBLIC_MARKETPLACE_URL', value);
    await open();
    await settle();
    expect(screen.getAllByText(TODAY)).toHaveLength(2);
    expect(priceCalls()).toBe(0);
  });

  it.each(['therapist', 'front_desk'] as UserRole[])('%s: no new request', async (role) => {
    useAuthStore.setState({ role });
    await open();
    await settle();
    expect(screen.getAllByText(TODAY)).toHaveLength(2);
    expect(priceCalls()).toBe(0);
  });

  it('nothing to add: no new request', async () => {
    catalog = [product('posture-tool', 'Posture Analysis', true)];
    await open();
    await settle();
    expect(screen.getByText('You have every tool available for your clinic.')).toBeTruthy();
    expect(priceCalls()).toBe(0);
  });
});
