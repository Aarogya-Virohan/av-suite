import '@testing-library/jest-dom/vitest';
import { cleanup, render } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach } from 'vitest';
import type { ReactElement } from 'react';
import { MeProvider } from '@/components/staff/session-context';
import type { Me } from '@/lib/types';
import { nav } from './next-mock';

afterEach(() => {
  cleanup();
  nav.replace.mockClear();
  nav.push.mockClear();
  nav.setSearch('');
});

/** Capability sets of the three roles the clinic uses. */
export const CAPS = {
  /** Provider: sends, reads results, refers. */
  therapist: ['patients.view', 'patients.create', 'screening.assign', 'screening.view', 'screening.refer'],
  /** Admin: sends and follows links, never reads results. */
  admin: [
    'patients.view', 'patients.create', 'screening.assign', 'screening.aggregates', 'screening.configure',
    'screening.delete', 'permissions.edit',
  ],
  /** Front desk: registers patients and sends links. */
  frontDesk: ['patients.view', 'patients.create', 'screening.assign'],
  /** Someone who can only open patients. */
  viewOnlyPatients: ['patients.view'],
} as const;

export function meFor(caps: readonly string[], role = 'therapist'): Me {
  return {
    user: { id: 'u1', email: 'u@example.test', name: 'Test User', role },
    active_workspace: { clinic_id: 'c1', name: 'Sunrise Physio' },
    active_products: [{ key: 'psycho-social-screening', status: 'enabled' }],
    capabilities: [...caps],
  } as Me;
}

export function renderAs(ui: ReactElement, caps: readonly string[], role = 'therapist') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MeProvider value={meFor(caps, role)}>{ui}</MeProvider>
    </QueryClientProvider>,
  );
}
