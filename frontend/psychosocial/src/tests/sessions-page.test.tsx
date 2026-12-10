// @vitest-environment jsdom
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, calls, setRoutes, type Ctx } from './fake-api';
import { nav } from './next-mock';
import { linkRequest, priority, row } from './fixtures';
import SessionsPage from '@/app/(staff)/sessions/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const flagged = row({ id: 'f1', referral_flag: true, risk_item_flag: true }, 'Meera Flagged');
const partial = row({ id: 'p1', status: 'in_progress', partial_risk: true, answered_count: 4, scales: [], completed_at: null }, 'Pooja Partial');
const quiet = row({ id: 'q1', status: 'in_progress', partial_risk: false, answered_count: 2, scales: [], completed_at: null }, 'Quiet Answering');
const waiting = row({ id: 'w1', status: 'pending', answered_count: 0, scales: [], completed_at: null, started_at: null }, 'Wanda Waiting');
const done = row({ id: 'd1' }, 'Dev Done');

function routes() {
  setRoutes({
    'GET /psychosocial/priority': [priority({ patient_name: 'Priya Priority' })],
    'GET /psychosocial/link-requests': [linkRequest()],
    'GET /psychosocial/due': [],
    'GET /psychosocial/sessions': ({ query }: Ctx) => {
      const status = query.get('status');
      if (status === 'completed' && query.get('flagged') === 'true') return [flagged];
      if (status === 'completed') return [done];
      if (status === 'in_progress') return [partial, quiet];
      if (status === 'pending') return [waiting];
      return [];
    },
  });
}

beforeEach(() => nav.replace.mockClear());

describe('To review page', () => {
  it('F15 Priority review is on top for screening.view', async () => {
    routes();
    renderAs(<SessionsPage />, CAPS.therapist);
    const region = await screen.findByRole('region', { name: /Priority review/ });
    expect(within(region).getByText('Priority Priority'.replace('Priority Priority', 'Priya Priority'))).toBeInTheDocument();
    const h = screen.getAllByRole('heading', { level: 2 }).map((x) => x.textContent);
    expect(h[0]).toMatch(/Priority review/);
    expect(h.indexOf('Results to review')).toBeGreaterThan(0);
    expect(screen.getByRole('heading', { level: 1, name: 'To review' })).toBeInTheDocument();
  });

  it('F17 "Results to review" lists completed and flagged results', async () => {
    routes();
    renderAs(<SessionsPage />, CAPS.therapist);
    const section = (await screen.findByRole('heading', { name: 'Results to review' })).closest('section')!;
    expect(await within(section).findAllByText('Meera Flagged')).not.toHaveLength(0);
    expect(within(section).queryByText('Pooja Partial')).toBeNull();
    expect(within(section).queryByText('Dev Done')).toBeNull();
  });

  it('F18 "Answered, not submitted" lists only in-progress rows with a risk answer', async () => {
    routes();
    renderAs(<SessionsPage />, CAPS.therapist);
    const section = (await screen.findByRole('heading', { name: 'Answered, not submitted' })).closest('section')!;
    expect(await within(section).findAllByText('Pooja Partial')).not.toHaveLength(0);
    expect(within(section).queryByText('Quiet Answering')).toBeNull();
    expect(within(section).queryByText('Meera Flagged')).toBeNull();
  });

  it('F16 keeps the other state views, named with the shared status words', async () => {
    routes();
    renderAs(<SessionsPage />, CAPS.therapist);
    const group = await screen.findByRole('group', { name: /Filter screenings/ });
    const names = within(group).getAllByRole('button').map((b) => b.textContent);
    expect(names).toEqual(['Answering', 'Waiting for patient', 'Done']);
    await userEvent.click(within(group).getByRole('button', { name: 'Waiting for patient' }));
    expect(await screen.findAllByText('Wanda Waiting')).not.toHaveLength(0);
    expect(called('GET', '/psychosocial/sessions?page=1&page_size=20&status=pending')).toBe(true);
    await userEvent.click(within(group).getByRole('button', { name: 'Done' }));
    expect(await screen.findAllByText('Dev Done')).not.toHaveLength(0);
    expect(screen.queryByText('In progress')).toBeNull();
    expect(screen.queryByText('Awaiting patient')).toBeNull();
  });

  it('F07 link requests and Due again have left this page', async () => {
    routes();
    renderAs(<SessionsPage />, [...CAPS.therapist]);
    await screen.findByRole('heading', { name: 'Results to review' });
    expect(screen.queryByRole('region', { name: /New link requests/ })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Due again' })).toBeNull();
    expect(screen.queryByRole('heading', { name: 'Due again' })).toBeNull();
    expect(called('GET', '/psychosocial/due')).toBe(false);
    expect(called('GET', '/psychosocial/link-requests')).toBe(false);
  });

  it('F32 send-only admin and front desk see calm copy, no results, and are not redirected', async () => {
    for (const [caps, role] of [[CAPS.admin, 'admin'], [CAPS.frontDesk, 'front_desk']] as const) {
      routes();
      const r = renderAs(<SessionsPage />, caps, role);
      expect(await screen.findByText('Screening answers are not turned on for you')).toBeInTheDocument();
      expect(screen.queryByRole('heading', { name: 'Results to review' })).toBeNull();
      expect(screen.queryByText('Meera Flagged')).toBeNull();
      expect(nav.replace).not.toHaveBeenCalled();
      expect(calls.some((c) => c.path.startsWith('/psychosocial/sessions'))).toBe(false);
      expect(calls.some((c) => c.path.startsWith('/psychosocial/priority'))).toBe(false);
      expect(screen.getByRole('link', { name: 'See links' })).toHaveAttribute('href', '/links');
      r.unmount();
    }
  });

  it('F32 someone who cannot send gets the same calm copy without a See links button', async () => {
    routes();
    renderAs(<SessionsPage />, CAPS.viewOnlyPatients, 'front_desk');
    expect(await screen.findByText('Screening answers are not turned on for you')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'See links' })).toBeNull();
    await waitFor(() => expect(nav.replace).not.toHaveBeenCalled());
  });
});
