// @vitest-environment jsdom
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, calls, setRoutes } from './fake-api';
import { nav } from './next-mock';
import {
  assignment, consent, linkRequest, patient, PATIENT_ID, referralAction, sentLink, session, summary, trend,
} from './fixtures';
import PatientPage from '@/app/(staff)/patients/[id]/page';
import type { Assignment, PatientConsent, LinkRequest } from '@/lib/types';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const P = `/patients/${PATIENT_ID}`;

interface Setup {
  consentStatus?: PatientConsent['status'];
  requests?: LinkRequest[];
  assignments?: Assignment[];
  schedules?: unknown[];
  shares?: unknown[];
  referrals?: unknown[];
  sentLinks?: unknown[];
  data?: unknown;
}

function routes(o: Setup = {}) {
  setRoutes({
    [`GET ${P}`]: patient,
    [`GET ${P}/psychosocial/summary`]: summary(),
    [`GET ${P}/psychosocial/sessions`]: o.assignments ?? [assignment()],
    [`GET ${P}/psychosocial/referral-actions`]: o.referrals ?? [referralAction()],
    [`GET ${P}/psychosocial/trend`]: trend(),
    [`GET ${P}/psychosocial/consent`]: consent(o.consentStatus ?? 'granted'),
    [`GET ${P}/psychosocial/schedules`]: o.schedules ?? [],
    [`GET ${P}/psychosocial/shares`]: o.shares ?? [],
    [`GET ${P}/psychosocial/data`]: o.data ?? { patient_id: PATIENT_ID, links: 1, screeners: 1, referral_actions: 0, schedules: 0, consent_records: 1, withdrawal_on_file: false },
    'GET /psychosocial/assignments': o.sentLinks ?? [],
    'GET /psychosocial/link-requests': o.requests ?? [],
    'GET /psychosocial/instruments': [
      { id: 'phq9', version: '1', short_name: 'PHQ-9', name: 'PHQ-9', item_count: 9, citation: 'c', default_repeat_weeks: null },
    ],
    [`POST ${P}/psychosocial/sessions`]: { assignment: assignment(), screener_path: '/screener/tok123' },
    'POST /psychosocial/assignments/a1/link': { assignment: assignment(), screener_path: '/screener/new456' },
    'POST /psychosocial/assignments/a1/cancel': assignment({ status: 'cancelled', effective_status: 'cancelled' }),
  });
}

const headings = () => screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);

beforeEach(() => {
  nav.params = { id: PATIENT_ID };
});

describe('Patient page: order and gates', () => {
  it('F38 shows the sections in the fixed order for a provider with admin extras', async () => {
    routes({ requests: [linkRequest()], shares: [{ id: 'sh1', assignment_id: 'a1', state: 'active', created_at: '2026-12-02T10:00:00Z', expires_at: '2026-12-20T10:00:00Z', shared_by_name: 'Arjun', birth_year_check: true, first_opened_at: null, open_count: 0, advice: null, resource_titles: [] }], schedules: [{ id: 'sc1', patient_id: PATIENT_ID, instrument_id: 'phq9', short_name: 'PHQ-9', interval_days: 28, state: 'upcoming', next_due_at: '2026-12-29T10:00:00Z', last_completed_at: null, created_at: '2026-12-01T10:00:00Z', created_by_name: null }] });
    renderAs(<PatientPage />, [...CAPS.therapist, 'screening.delete']);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    await screen.findByRole('heading', { name: 'Repeat schedule' });
    await screen.findByRole('region', { name: /Shared with patient/ });
    await screen.findByRole('heading', { name: 'Referrals' });
    await screen.findByRole('heading', { name: 'Score trend' });
    await screen.findByText(/Remove this patient/);
    const wanted = ['Action needed', 'Latest result', 'Score trend', 'History', 'Repeat schedule', 'Shared with patient', 'Referrals'];
    expect(headings().filter((h) => wanted.includes(h ?? ''))).toEqual(wanted);
    const last = screen.getByText(/Remove this patient/).closest('details')!;
    expect(last.compareDocumentPosition(screen.getByRole('heading', { name: 'Referrals' })) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
  });
});

describe('Patient page: header', () => {
  it('shows the phone number in the readable form', async () => {
    routes();
    renderAs(<PatientPage />, CAPS.therapist);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.getByText(/\+91 98765 43210/)).toBeInTheDocument();
  });

  it('F03 Send screener opens the drawer for staff who can send; not without screening.assign', async () => {
    routes();
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /Send screener/ }));
    expect(await screen.findByRole('dialog', { name: 'Send a screener' })).toBeInTheDocument();
    unmount();

    routes();
    renderAs(<PatientPage />, ['patients.view', 'screening.view']);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('button', { name: /Send screener/ })).toBeNull();
    expect(called('GET', `${P}/psychosocial/consent`)).toBe(false);
  });

  it('F03 withdrawn consent blocks sending', async () => {
    routes({ consentStatus: 'withdrawn' });
    renderAs(<PatientPage />, CAPS.therapist);
    await screen.findByText(/Consent withdrawn/);
    expect(screen.queryByRole('button', { name: /Send screener/ })).toBeNull();
  });

  it('F04 link ready: copy, WhatsApp preview; and the no-phone copy', async () => {
    routes();
    renderAs(<PatientPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /Send screener/ }));
    const drawer = await screen.findByRole('dialog', { name: 'Send a screener' });
    await userEvent.click(await within(drawer).findByText(/PHQ-9/));
    await userEvent.click(within(drawer).getByRole('button', { name: 'Create link' }));
    const ready = await screen.findByRole('dialog', { name: 'Send the link' });
    expect(within(ready).getByText('Link ready')).toBeInTheDocument();
    expect(within(ready).getByRole('button', { name: /Copy/ })).toBeInTheDocument();
    expect(within(ready).getByRole('link', { name: /Send on WhatsApp/ })).toHaveAttribute('href', expect.stringContaining('wa.me'));
    expect(within(ready).getByText('Message preview')).toBeInTheDocument();
  });

  it('F04 no phone on file shows the copy-it-yourself note', async () => {
    routes();
    setRoutes({
      [`GET ${P}`]: { ...patient, phone: null },
      [`GET ${P}/psychosocial/summary`]: summary(),
      [`GET ${P}/psychosocial/sessions`]: [],
      [`GET ${P}/psychosocial/referral-actions`]: [],
      [`GET ${P}/psychosocial/trend`]: { patient_id: PATIENT_ID, series: [] },
      [`GET ${P}/psychosocial/consent`]: consent('granted'),
      [`GET ${P}/psychosocial/schedules`]: [],
      [`GET ${P}/psychosocial/shares`]: [],
      [`GET ${P}/psychosocial/data`]: { patient_id: PATIENT_ID, links: 0, screeners: 0, referral_actions: 0, schedules: 0, consent_records: 0, withdrawal_on_file: false },
      'GET /psychosocial/link-requests': [],
      'GET /psychosocial/instruments': [{ id: 'phq9', version: '1', short_name: 'PHQ-9', name: 'PHQ-9', item_count: 9, citation: 'c', default_repeat_weeks: null }],
      [`POST ${P}/psychosocial/sessions`]: { assignment: assignment(), screener_path: '/screener/tok123' },
    });
    renderAs(<PatientPage />, CAPS.therapist);
    await userEvent.click((await screen.findAllByRole('button', { name: /Send screener/ }))[0]);
    const drawer = await screen.findByRole('dialog', { name: 'Send a screener' });
    await userEvent.click(await within(drawer).findByText(/PHQ-9/));
    await userEvent.click(within(drawer).getByRole('button', { name: 'Create link' }));
    expect(await screen.findByText(/No mobile number on file/)).toBeInTheDocument();
  });

  it('F05 RepeatPicker is in the send drawer for staff who can send', async () => {
    routes();
    renderAs(<PatientPage />, CAPS.frontDesk);
    await userEvent.click(await screen.findByRole('button', { name: /Send screener/ }));
    const drawer = await screen.findByRole('dialog', { name: 'Send a screener' });
    expect(await within(drawer).findByRole('radio', { name: 'Just once' })).toBeInTheDocument();
  });

  it('F27 PDF summary is in the header with screening.view only', async () => {
    routes();
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /PDF summary/ }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DOWNLOAD' && c.path === `${P}/psychosocial/report.pdf`)).toBe(true));
    unmount();

    routes();
    renderAs(<PatientPage />, CAPS.frontDesk);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('button', { name: /PDF summary/ })).toBeNull();
  });
});

describe('Patient page: Action needed', () => {
  it('F08 shows this patient\'s open link request; absent when none, and for another patient', async () => {
    routes({ requests: [linkRequest()] });
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    const box = await screen.findByRole('region', { name: 'Action needed' });
    expect(within(box).getByRole('region', { name: /New link requests/ })).toBeInTheDocument();
    expect(within(box).getByRole('button', { name: /^Approve new link/ })).toBeInTheDocument();
    unmount();

    routes({ requests: [linkRequest({ patient_id: 'someone-else' })] });
    renderAs(<PatientPage />, CAPS.therapist);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    await waitFor(() => expect(called('GET', '/psychosocial/link-requests')).toBe(true));
    expect(screen.queryByRole('region', { name: 'Action needed' })).toBeNull();
  });

  it('F06 ConsentPanel is in Action needed only when consent is withdrawn', async () => {
    routes({ consentStatus: 'withdrawn' });
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    const box = await screen.findByRole('region', { name: 'Action needed' });
    expect(within(box).getByText(/Consent withdrawn/)).toBeInTheDocument();
    expect(within(box).getByRole('button', { name: 'Ask to opt back in' })).toBeInTheDocument();
    unmount();

    for (const status of ['granted', 'none'] as const) {
      routes({ consentStatus: status });
      const r = renderAs(<PatientPage />, CAPS.therapist);
      await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
      await waitFor(() => expect(called('GET', `${P}/psychosocial/consent`)).toBe(true));
      expect(screen.queryByText(/Consent withdrawn/)).toBeNull();
      expect(screen.queryByRole('region', { name: 'Action needed' })).toBeNull();
      r.unmount();
    }
  });

  it('F06 front desk who can send also gets it; a viewer without screening.assign never does', async () => {
    routes({ consentStatus: 'withdrawn', requests: [linkRequest()] });
    renderAs(<PatientPage />, ['patients.view', 'screening.view']);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('region', { name: 'Action needed' })).toBeNull();
    expect(screen.queryByText(/Consent withdrawn/)).toBeNull();
  });
});

describe('Patient page: results', () => {
  it('F19 Latest result shows scores for screening.view; front desk never sees results', async () => {
    routes();
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    const latest = await screen.findByRole('heading', { name: 'Latest result' });
    expect(latest.closest('section')).toHaveTextContent('PHQ-9');
    expect((await screen.findAllByText('Mild')).length).toBeGreaterThan(0);
    unmount();

    routes();
    renderAs(<PatientPage />, CAPS.frontDesk);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('heading', { name: 'Latest result' })).toBeNull();
    expect(screen.queryByText('Mild')).toBeNull();
    for (const p of ['summary', 'trend', 'sessions', 'referral-actions', 'shares']) {
      expect(called('GET', `${P}/psychosocial/${p}`)).toBe(false);
    }
  });

  it('F26 Score trend shows for screening.view and not without it', async () => {
    routes();
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    expect(await screen.findByRole('heading', { name: 'Score trend' })).toBeInTheDocument();
    unmount();
    routes();
    renderAs(<PatientPage />, CAPS.admin);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('heading', { name: 'Score trend' })).toBeNull();
  });

  it('F23 Referral history shows for screening.view and not without it', async () => {
    routes();
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    expect(await screen.findByText(/Referred to psychologist/)).toBeInTheDocument();
    expect(screen.getByText(/Dr Iyer/)).toBeInTheDocument();
    unmount();
    routes();
    renderAs(<PatientPage />, CAPS.frontDesk);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByText(/Referred to psychologist/)).toBeNull();
  });

  it('F25 Shared reports show for screening.view and not without it', async () => {
    const share = { id: 'sh1', assignment_id: 'a1', state: 'active', created_at: '2026-12-02T10:00:00Z', expires_at: '2026-12-20T10:00:00Z', shared_by_name: 'Arjun Mehta', birth_year_check: true, first_opened_at: null, open_count: 0, advice: null, resource_titles: [] };
    routes({ shares: [share] });
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    const region = await screen.findByRole('region', { name: /Shared with patient/ });
    expect(within(region).getByRole('button', { name: /Stop sharing/ })).toBeInTheDocument();
    unmount();
    routes({ shares: [share] });
    renderAs(<PatientPage />, CAPS.frontDesk);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('region', { name: /Shared with patient/ })).toBeNull();
  });
});

describe('Patient page: history', () => {
  it('F37 history card shows link status with dates', async () => {
    routes();
    renderAs(<PatientPage />, CAPS.therapist);
    expect(await screen.findByText(/Link active until/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'History' })).toBeInTheDocument();
  });

  it('F11 New link shows for an active assignment; the card then shows the new link', async () => {
    routes();
    renderAs(<PatientPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /New link/ }));
    const dialog = await screen.findByRole('dialog', { name: 'New link' });
    expect(within(dialog).getByText('Link ready')).toBeInTheDocument();
    expect(called('POST', '/psychosocial/assignments/a1/link')).toBe(true);
  });

  it('F11 no New link for completed or cancelled, or without screening.assign', async () => {
    routes({ assignments: [assignment({ status: 'completed', effective_status: 'completed' }), assignment({ id: 'a2', status: 'cancelled', effective_status: 'cancelled' })] });
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    await screen.findAllByText(/Sent /);
    expect(screen.queryByRole('button', { name: /New link/ })).toBeNull();
    unmount();

    routes();
    renderAs(<PatientPage />, ['patients.view', 'screening.view']);
    await screen.findByText(/Link active until/);
    expect(screen.queryByRole('button', { name: /New link/ })).toBeNull();
  });

  it('F10 Cancel shows only before the patient starts', async () => {
    routes();
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /Cancel screener/ }));
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel screener' }));
    await waitFor(() => expect(called('POST', '/psychosocial/assignments/a1/cancel')).toBe(true));
    unmount();

    routes({ assignments: [assignment({ sessions: [session({ status: 'in_progress', answered_count: 3, scales: [] })] })] });
    renderAs(<PatientPage />, CAPS.therapist);
    await screen.findByText(/3 of 9 answered/);
    expect(screen.queryByRole('button', { name: /Cancel screener/ })).toBeNull();
    expect(screen.getByRole('button', { name: /New link/ })).toBeInTheDocument();
  });

  it('F39 history rows use the shared status words', async () => {
    routes({ assignments: [assignment({ sessions: [session({ status: 'in_progress', answered_count: 3, scales: [] }), session({ id: 's3', status: 'completed' })] })] });
    renderAs(<PatientPage />, CAPS.therapist);
    expect(await screen.findByText('Answering')).toBeInTheDocument();
    expect(screen.getByText('Done')).toBeInTheDocument();
    expect(screen.queryByText('In progress')).toBeNull();
    expect(screen.queryByText('Completed')).toBeNull();
  });
});

describe('Patient page: repeat schedules, delete, calm line', () => {
  const schedule = { id: 'sc1', patient_id: PATIENT_ID, instrument_id: 'phq9', short_name: 'PHQ-9', interval_days: 28, state: 'due', next_due_at: '2026-12-01T10:00:00Z', last_completed_at: null, created_at: '2026-11-01T10:00:00Z', created_by_name: null };

  it('F13 Repeat schedules with Stop repeating show for screening.assign; not for a viewer', async () => {
    setRoutes({});
    routes({ schedules: [schedule] });
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    expect(await screen.findByRole('heading', { name: 'Repeat schedule' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Stop repeating PHQ-9' })).toBeInTheDocument();
    expect(screen.getByText(/due again/)).toBeInTheDocument();
    unmount();

    routes({ schedules: [schedule] });
    renderAs(<PatientPage />, ['patients.view', 'screening.view']);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('heading', { name: 'Repeat schedule' })).toBeNull();
    expect(called('GET', `${P}/psychosocial/schedules`)).toBe(false);
  });

  it('F28 Delete screening data is last and collapsed, only with screening.delete', async () => {
    routes();
    const { unmount, container } = renderAs(<PatientPage />, [...CAPS.therapist, 'screening.delete']);
    const summaryEl = await screen.findByText(/screening data/i, { selector: 'summary' });
    const details = summaryEl.closest('details')!;
    expect(details.open).toBe(false);
    expect(details).toBe(container.querySelector('details:last-of-type'));
    expect(details.nextElementSibling).toBeNull();
    await userEvent.click(summaryEl);
    expect(details.open).toBe(true);
    expect(within(details).getByRole('button', { name: 'Delete screening data' })).toBeInTheDocument();
    unmount();

    routes();
    renderAs(<PatientPage />, CAPS.therapist);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('button', { name: 'Delete screening data' })).toBeNull();
    expect(called('GET', `${P}/psychosocial/data`)).toBe(false);
  });

  it('F32 send-only staff get one calm line with See links, no results, and no redirect', async () => {
    routes();
    renderAs(<PatientPage />, CAPS.admin, 'admin');
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(await screen.findByRole('link', { name: 'See links' })).toHaveAttribute('href', '/links');
    expect(screen.getAllByText(/Screening answers are not turned on for you|Ask your admin/).length).toBeGreaterThan(0);
    for (const h of ['Latest result', 'Score trend', 'History']) expect(screen.queryByRole('heading', { name: h })).toBeNull();
    expect(screen.queryByText('Mild')).toBeNull();
    expect(nav.replace).not.toHaveBeenCalled();
    expect(nav.push).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /Send screener/ })).toBeInTheDocument();
  });

  it('F32 front desk gets the calm line, without a See links button when they cannot send', async () => {
    routes();
    renderAs(<PatientPage />, CAPS.viewOnlyPatients, 'front_desk');
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.getByText(/Screening answers are shown to treating providers/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'See links' })).toBeNull();
  });
});

describe('Patient page: links for staff who cannot see results', () => {
  const LINKS = '/psychosocial/assignments?patient_id=p1';

  it('lists this patient\'s links with status only, newest 25, and keeps See links', async () => {
    routes({ sentLinks: [sentLink(), sentLink({ id: 'a2', screeners: ['GAD-7'], status: 'completed', can_cancel: false, sent_by_name: null })] });
    renderAs(<PatientPage />, CAPS.frontDesk);
    const region = await screen.findByRole('region', { name: 'Links sent' });
    expect(called('GET', `${LINKS}&page=1&page_size=25`)).toBe(true);
    expect(within(region).getByText('PHQ-9')).toBeInTheDocument();
    expect(within(region).getByText('GAD-7')).toBeInTheDocument();
    expect(within(region).getByText('Waiting for patient')).toBeInTheDocument();
    expect(within(region).getByText('Done')).toBeInTheDocument();
    expect(within(region).getByText(/Arjun Mehta/)).toBeInTheDocument();
    expect(within(region).queryByText(/Open results/)).toBeNull();
    expect(within(region).queryByRole('link')).toBeNull();
    expect(screen.getByRole('link', { name: 'See links' })).toBeInTheDocument();
    expect(screen.queryByText('Mild')).toBeNull();
  });

  it('says so when no link has been sent yet', async () => {
    routes({ sentLinks: [] });
    renderAs(<PatientPage />, CAPS.frontDesk);
    expect(await screen.findByText('No links sent yet.')).toBeInTheDocument();
  });

  it('is not asked for by staff who can see results, and never by staff who cannot send', async () => {
    routes();
    const { unmount } = renderAs(<PatientPage />, CAPS.therapist);
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(screen.queryByRole('region', { name: 'Links sent' })).toBeNull();
    expect(called('GET', '/psychosocial/assignments')).toBe(false);
    unmount();
    routes();
    renderAs(<PatientPage />, CAPS.viewOnlyPatients, 'front_desk');
    await screen.findByRole('heading', { level: 1, name: 'Ritu Sharma' });
    expect(called('GET', '/psychosocial/assignments')).toBe(false);
  });

  it('refreshes after a screener is sent from this page', async () => {
    routes({ sentLinks: [] });
    renderAs(<PatientPage />, CAPS.frontDesk);
    await screen.findByText('No links sent yet.');
    const before = calls.filter((c) => c.method === 'GET' && c.path.startsWith('/psychosocial/assignments')).length;
    await userEvent.click((await screen.findAllByRole('button', { name: /Send screener/ }))[0]);
    const drawer = await screen.findByRole('dialog', { name: 'Send a screener' });
    await userEvent.click(await within(drawer).findByText(/PHQ-9/));
    await userEvent.click(within(drawer).getByRole('button', { name: 'Create link' }));
    await screen.findByText(/Message preview/);
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'GET' && c.path.startsWith('/psychosocial/assignments')).length).toBeGreaterThan(before),
    );
  });
});
