import { afterEach, describe, expect, it, vi } from 'vitest';
import { marketplaceUrl } from './marketplace';

afterEach(() => vi.unstubAllEnvs());

describe('marketplaceUrl', () => {
  it.each([
    ['https://market.example.com', 'https://market.example.com'],
    ['https://market.example.com/', 'https://market.example.com'],
    [' https://example.com/shop// ', 'https://example.com/shop'],
    ['http://localhost:3004/', 'http://localhost:3004'],
  ])('%s is used without a slash at the end', (value, expected) => {
    vi.stubEnv('NEXT_PUBLIC_MARKETPLACE_URL', value);
    expect(marketplaceUrl()).toBe(expected);
  });

  it.each([
    undefined,
    '',
    '  ',
    'market.example.com',
    '/market',
    'https://',
    'http://market.example.com',
    'http://localhost.example.com',
    'ftp://market.example.com',
    'javascript:alert(1)',
    'https://market.example.com/?a=1',
    'https://market.example.com/#tools',
  ])('%s switches the marketplace off', (value) => {
    vi.stubEnv('NEXT_PUBLIC_MARKETPLACE_URL', value);
    expect(marketplaceUrl()).toBeNull();
  });
});
