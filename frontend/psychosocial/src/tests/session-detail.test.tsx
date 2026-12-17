// @vitest-environment jsdom
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, setRoutes } from './fake-api';
import { nav } from './next-mock';
import { detail, referralAction, session } from './fixtures';
import type { InstrumentId } from '@/lib/types';
import SessionDetailPage from '@/app/(staff)/sessions/[id]/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const contact = { id: 'c1', name: 'Dr Iyer', role: 'Psychologist', phone: null, email: null, note: null, archived: false, updated_at: '2026-12-01T10:00:00Z', updated_by_name: null };

function routes(d = detail()) {
  setRoutes({
    'GET /psychosocial/sessions/s1': d,
    'GET /psychosocial/referral-contacts': [contact],
    'GET /psychosocial/share-options': { resources: [], advice_chips: [], advice_max: 3, custom_links_max: 2 },
    'GET /patients/p1': { id: 'p1', first_name: 'Ritu', last_name: 'Sharma', phone: '9876543210', age: 40, date_of_birth: null, gender: null, status: 'active' },
  });
}

beforeEach(() => {
  nav.params = { id: 's1' };
});

describe('Screening detail page', () => {
  it('F20 shows scales, baseline, reasons, risk banner, flag chips and every answer for screening.view', async () => {
    routes();
    renderAs(<SessionDetailPage />, CAPS.therapist);
    expect(await screen.findByRole('heading', { level: 1, name: /PHQ-9/ })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Thoughts of self-harm reported');
    expect(screen.getByText('Total score is at the referral level')).toBeInTheDocument();
    expect(screen.getAllByText('Several days').length).toBeGreaterThan(1);
    expect(screen.getByText('Referral suggested')).toBeInTheDocument();
    expect(screen.getByText(/Moderately severe/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Answers' })).toBeInTheDocument();
  });

  it('F20 renders nothing of it, and asks for no data, without screening.view', async () => {
    routes();
    renderAs(<SessionDetailPage />, CAPS.frontDesk, 'front_desk');
    expect(await screen.findByText('Screening answers are not turned on for you')).toBeInTheDocument();
    expect(screen.getByText('Screening answers are shown to treating providers.')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Answers' })).toBeNull();
    expect(called('GET', '/psychosocial/sessions/s1')).toBe(false);
  });

  it('F21 referral form shows only with screening.refer', async () => {
    routes();
    const t = renderAs(<SessionDetailPage />, CAPS.therapist);
    expect(await screen.findByLabelText('Record what you did')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save action' })).toBeInTheDocument();
    t.unmount();

    routes(detail({ referral_actions: [referralAction()] }));
    renderAs(<SessionDetailPage />, ['patients.view', 'screening.view']);
    expect(await screen.findByText('Referred to psychologist')).toBeInTheDocument();
    expect(screen.queryByLabelText('Record what you did')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Save action' })).toBeNull();
    expect(called('GET', '/psychosocial/referral-contacts')).toBe(false);
  });

  it('F24 Share with patient shows for a completed PHQ-9 or GAD-7 only', async () => {
    routes();
    const t = renderAs(<SessionDetailPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /Share with patient/ }));
    expect(await screen.findByRole('dialog', { name: 'Share with patient' })).toBeInTheDocument();
    t.unmount();

    // Any other screener ('tstmulti' is made up, tests only) has no share.
    routes(detail({ session: session({ instrument_id: 'tstmulti' as InstrumentId, short_name: 'TST-2' }) }));
    const u = renderAs(<SessionDetailPage />, CAPS.therapist);
    await screen.findByRole('heading', { level: 1, name: /TST-2/ });
    expect(screen.queryByRole('button', { name: /Share with patient/ })).toBeNull();
    u.unmount();

    routes(detail({ session: session({ status: 'in_progress', scales: [], completed_at: null }) }));
    renderAs(<SessionDetailPage />, CAPS.therapist);
    await screen.findByText(/Answering/);
    expect(screen.queryByRole('button', { name: /Share with patient/ })).toBeNull();
  });
});
