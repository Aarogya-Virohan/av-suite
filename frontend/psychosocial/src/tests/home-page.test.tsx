// @vitest-environment jsdom
import { waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { nav } from './next-mock';
import Home from '@/app/(staff)/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

describe('Home page "/"', () => {
  it('F38 goes to the first nav item the user can see', async () => {
    const cases: [readonly string[], string][] = [
      [CAPS.therapist, '/patients'],
      [CAPS.admin, '/patients'],
      [['screening.view', 'screening.assign'], '/sessions'],
      [['screening.assign'], '/links'],
      [['screening.aggregates'], '/reports'],
    ];
    for (const [caps, target] of cases) {
      nav.replace.mockClear();
      const r = renderAs(<Home />, caps);
      await waitFor(() => expect(nav.replace).toHaveBeenCalledWith(target));
      r.unmount();
    }
  });
});
