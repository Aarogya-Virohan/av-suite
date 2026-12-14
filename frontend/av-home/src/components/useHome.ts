'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ApiError, apiFetch, SUSPENDED_CODE } from '../lib/api';
import type { CatalogItem, InstalledItem, PlatformContext } from '../lib/products';
import { clearSession, getToken, tokenExpired } from '../lib/session';

export interface HomeData {
  ctx: PlatformContext;
  installed: InstalledItem[];
  catalog?: CatalogItem[];
}

type State =
  | { kind: 'loading' }
  | { kind: 'ready'; data: HomeData }
  | { kind: 'paused' }
  | { kind: 'error'; message: string };

/** Signed-in data for a page. No valid session: back to the sign-in page. */
export function useHome(opts: { catalog?: boolean } = {}): { state: State; reload: () => void } {
  const router = useRouter();
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [tick, setTick] = useState(0);
  const wantCatalog = !!opts.catalog;

  useEffect(() => {
    let alive = true;
    if (tokenExpired(getToken())) {
      clearSession();
      router.replace('/login');
      return;
    }
    (async () => {
      try {
        const [ctx, installed, catalog] = await Promise.all([
          apiFetch<PlatformContext>('/me'),
          apiFetch<InstalledItem[]>('/marketplace/installed'),
          wantCatalog ? apiFetch<CatalogItem[]>('/marketplace/products') : Promise.resolve(undefined),
        ]);
        if (alive) setState({ kind: 'ready', data: { ctx, installed, catalog } });
      } catch (e) {
        if (!alive) return;
        const err = e as ApiError;
        if (err.status === 401) {
          router.replace('/login?expired=1');
          return;
        }
        if (err.code === SUSPENDED_CODE) {
          setState({ kind: 'paused' });
          return;
        }
        setState({ kind: 'error', message: err.message || 'Something did not work. Please try again.' });
      }
    })();
    return () => {
      alive = false;
    };
  }, [router, wantCatalog, tick]);

  return { state, reload: () => setTick((t) => t + 1) };
}
