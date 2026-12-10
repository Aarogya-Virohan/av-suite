import { vi } from 'vitest';
import React from 'react';

export const nav = {
  path: '/',
  params: {} as Record<string, string>,
  replace: vi.fn(),
  push: vi.fn(),
};

export const nextNavigationMock = {
  useRouter: () => ({ replace: nav.replace, push: nav.push, back: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => nav.path,
  useParams: () => nav.params,
  useSearchParams: () => new URLSearchParams(),
  redirect: vi.fn(),
};

export const nextLinkMock = {
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode } & Record<string, unknown>) =>
    React.createElement('a', { href, ...rest }, children),
};
