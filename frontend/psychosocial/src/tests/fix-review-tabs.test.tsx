// @vitest-environment jsdom
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { setRoutes, type Ctx } from './fake-api';
import { row } from './fixtures';
import SessionsPage from '@/app/(staff)/sessions/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

function routes(has: Record<string, string[]>, firstFails = false) {
  setRoutes({
    'GET /psychosocial/priority': [],
    'GET /psychosocial/sessions': ({ query }: Ctx) => {
      if (query.get('flagged')) return [];
      if (firstFails && query.get('page_size') === '1') return new Error('No connection');
      return (has[query.get('status')!] ?? []).map((name, i) => row({ id: `${query.get('status')}${i}` }, name));
    },
  });
}
const tab = (name: string) => within(screen.getByRole('group', { name: /Filter screenings/ })).getByRole('button', { name });

it('LIVE-D10: All screenings opens on the first tab that has something', async () => {
  routes({ completed: ['Dev Done'] });
  renderAs(<SessionsPage />, CAPS.therapist);
  expect(await screen.findAllByText('Dev Done')).not.toHaveLength(0);
  expect(tab('Done')).toHaveAttribute('aria-pressed', 'true');
  expect(screen.queryByText('No screenings here yet')).toBeNull();
  // A person can still look at an empty tab.
  await userEvent.click(tab('Answering'));
  expect(await screen.findByText('No screenings here yet')).toBeInTheDocument();
});

it('LIVE-D10: with nothing anywhere, or when the check fails, it opens on Answering as before', async () => {
  routes({});
  const r = renderAs(<SessionsPage />, CAPS.therapist);
  expect(await screen.findByText('No screenings here yet')).toBeInTheDocument();
  expect(tab('Answering')).toHaveAttribute('aria-pressed', 'true');
  r.unmount();
  routes({ in_progress: ['Quiet Answering'] }, true);
  renderAs(<SessionsPage />, CAPS.therapist);
  await waitFor(() => expect(tab('Answering')).toHaveAttribute('aria-pressed', 'true'));
  expect(await screen.findAllByText('Quiet Answering')).not.toHaveLength(0);
});
