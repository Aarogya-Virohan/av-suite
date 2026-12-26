import { vi } from 'vitest';
import React from 'react';

// The query string of the page. router.replace writes it, so a list that keeps its state in the URL
// re-renders the way it does in the browser.
let search = '';
const listeners = new Set<() => void>();
const setSearch = (value: string) => {
  search = value;
  listeners.forEach((l) => l());
};

export const nav = {
  path: '/',
  params: {} as Record<string, string>,
  replace: vi.fn((url?: string) => {
    if (typeof url === 'string') setSearch(url.includes('?') ? url.slice(url.indexOf('?') + 1) : '');
  }),
  push: vi.fn(),
  setSearch,
};

export const nextNavigationMock = {
  useRouter: () => ({ replace: nav.replace, push: nav.push, back: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => nav.path,
  useParams: () => nav.params,
  useSearchParams: () => {
    const current = React.useSyncExternalStore(
      (cb) => {
        listeners.add(cb);
        return () => listeners.delete(cb);
      },
      () => search,
      () => search,
    );
    return React.useMemo(() => new URLSearchParams(current), [current]);
  },
  redirect: vi.fn(),
};

export const nextLinkMock = {
  default: ({
    href,
    children,
    onNavigate,
    ...rest
  }: { href: string; children: React.ReactNode; onNavigate?: () => void } & Record<string, unknown>) =>
    React.createElement(
      'a',
      {
        href,
        ...rest,
        // Like next/link: onNavigate runs only when the page itself changes, not for a new tab.
        ...(onNavigate
          ? { onClick: (e: React.MouseEvent) => { if (!(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)) onNavigate(); } }
          : {}),
      },
      children,
    ),
};
