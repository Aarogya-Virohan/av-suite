// @vitest-environment jsdom
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, calls, setRoutes } from './fake-api';
import { assignment, linkRequest, patient, PATIENT_ID, sentLink } from './fixtures';
import LinksPage from '@/app/(staff)/links/page';
import type { SentLink } from '@/lib/types';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const due = { id: 'sc1', patient_id: PATIENT_ID, patient_name: 'Dora Due', instrument_id: 'phq9', short_name: 'PHQ-9', interval_days: 28, state: 'due', next_due_at: '2026-12-01T10:00:00Z', last_completed_at: null, created_at: '2026-11-01T10:00:00Z', created_by_name: null };

function routes(links: SentLink[], extra: Record<string, unknown> = {}) {
  setRoutes({
    'GET /psychosocial/link-requests': [linkRequest()],
    'GET /psychosocial/due': [due],
    'GET /psychosocial/assignments': links,
    [`GET /patients/${PATIENT_ID}`]: patient,
    'POST /psychosocial/assignments/a1/link': { assignment: assignment(), screener_path: '/screener/fresh789' },
    'POST /psychosocial/assignments/a1/cancel': {},
    ...extra,
  });
}

const rowFor = (text: string) =>
  screen.getAllByRole('row').find((r) => r.textContent?.includes(text)) as HTMLElement;

describe('Links page', () => {
  it('F07 puts link requests on top, then the Due list, then the link list', async () => {
    routes([sentLink()]);
    renderAs(<LinksPage />, CAPS.admin, 'admin');
    await screen.findByRole('region', { name: /New link requests/ });
    expect(screen.getByRole('heading', { level: 1, name: 'Links' })).toBeInTheDocument();
    const h = screen.getAllByRole('heading', { level: 2 }).map((x) => x.textContent);
    expect(h.indexOf('New link requests')).toBeLessThan(h.indexOf('Due list'));
    expect(h.indexOf('Due list')).toBeLessThan(h.indexOf('All links'));
  });

  it('F14 the Due list shows for send-only admin, using screening.assign only', async () => {
    routes([sentLink()]);
    renderAs(<LinksPage />, CAPS.admin, 'admin');
    expect(await screen.findByText('Dora Due')).toBeInTheDocument();
    expect(called('GET', '/psychosocial/due')).toBe(true);
    expect(calls.some((c) => c.path.startsWith('/psychosocial/sessions') || c.path.startsWith('/psychosocial/priority'))).toBe(false);
  });

  it('F14 and F07 nothing of it renders without screening.assign', async () => {
    routes([sentLink()]);
    renderAs(<LinksPage />, ['patients.view', 'screening.view'], 'therapist');
    expect(await screen.findByText(/don't have access to sent links/)).toBeInTheDocument();
    expect(screen.queryByText('Dora Due')).toBeNull();
    expect(screen.queryByRole('region', { name: /New link requests/ })).toBeNull();
    expect(calls.filter((c) => c.path.startsWith('/psychosocial/')).length).toBe(0);
  });

  it('F36 lists links with status only, and never any result', async () => {
    routes([sentLink(), sentLink({ id: 'a2', status: 'completed', can_cancel: false, patient_name: 'Cara Completed' })]);
    renderAs(<LinksPage />, CAPS.admin, 'admin');
    await screen.findAllByText('Cara Completed');
    expect(within(rowFor('Cara Completed')).getByText('Done')).toBeInTheDocument();
    expect(within(rowFor('Cara Completed')).getByText(/Screening answers are not turned on for you|Ask your admin/)).toBeInTheDocument();
    expect(screen.queryByText(/self-harm|severe|referral/i)).toBeNull();
    const group = screen.getByRole('group', { name: 'Filter links' });
    expect(within(group).getAllByRole('button').map((b) => b.textContent)).toEqual(['All', 'Waiting for patient', 'Done', 'Link closed', 'Cancelled']);
    await userEvent.click(within(group).getByRole('button', { name: 'Link closed' }));
    await waitFor(() => expect(called('GET', '/psychosocial/assignments?page=1&page_size=25&status=expired')).toBe(true));
  });

  it('F39 status words on the list are the shared ones', async () => {
    routes([
      sentLink({ id: 'a1', patient_name: 'Wanda W', status: 'pending' }),
      sentLink({ id: 'a2', patient_name: 'Exa E', status: 'expired' }),
      sentLink({ id: 'a3', patient_name: 'Can C', status: 'cancelled', can_cancel: false }),
    ]);
    renderAs(<LinksPage />, CAPS.admin, 'admin');
    await screen.findAllByText('Wanda W');
    expect(within(rowFor('Wanda W')).getByText('Waiting for patient')).toBeInTheDocument();
    expect(within(rowFor('Exa E')).getByText('Link closed')).toBeInTheDocument();
    expect(within(rowFor('Can C')).getByText('Cancelled')).toBeInTheDocument();
    for (const old of ['Pending', 'Completed', 'No longer active']) expect(screen.queryByText(old)).toBeNull();
  });

  it('F09 Cancel link shows only where the server allows it', async () => {
    routes([sentLink({ id: 'a1', patient_name: 'Can Cancel' }), sentLink({ id: 'a2', patient_name: 'No Cancel', can_cancel: false, status: 'pending' })]);
    renderAs(<LinksPage />, CAPS.admin, 'admin');
    await screen.findAllByText('Can Cancel');
    expect(within(rowFor('Can Cancel')).getByRole('button', { name: /Cancel link/ })).toBeInTheDocument();
    expect(within(rowFor('No Cancel')).queryByRole('button', { name: /Cancel link/ })).toBeNull();
    await userEvent.click(within(rowFor('Can Cancel')).getByRole('button', { name: /Cancel link/ }));
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel link' }));
    await waitFor(() => expect(called('POST', '/psychosocial/assignments/a1/cancel')).toBe(true));
  });

  it('F12 Send new link: shown for waiting and closed links, not for done or cancelled', async () => {
    routes([
      sentLink({ id: 'a1', patient_name: 'Wanda W', status: 'pending' }),
      sentLink({ id: 'a2', patient_name: 'Exa E', status: 'expired', can_cancel: false }),
      sentLink({ id: 'a3', patient_name: 'Dee D', status: 'completed', can_cancel: false }),
      sentLink({ id: 'a4', patient_name: 'Can C', status: 'cancelled', can_cancel: false }),
    ]);
    renderAs(<LinksPage />, CAPS.admin, 'admin');
    await screen.findAllByText('Wanda W');
    expect(within(rowFor('Wanda W')).getByRole('button', { name: /Send new link/ })).toBeInTheDocument();
    expect(within(rowFor('Exa E')).getByRole('button', { name: /Send new link/ })).toBeInTheDocument();
    expect(within(rowFor('Dee D')).queryByRole('button', { name: /Send new link/ })).toBeNull();
    expect(within(rowFor('Can C')).queryByRole('button', { name: /Send new link/ })).toBeNull();
  });

  it('F12 clicking it creates the link and shows it with the WhatsApp message', async () => {
    routes([sentLink({ id: 'a1', patient_name: 'Wanda W' })]);
    renderAs(<LinksPage />, CAPS.admin, 'admin');
    await screen.findAllByText('Wanda W');
    await userEvent.click(within(rowFor('Wanda W')).getByRole('button', { name: /Send new link/ }));
    const dialog = await screen.findByRole('dialog', { name: 'New link' });
    expect(within(dialog).getByText('Link ready')).toBeInTheDocument();
    expect(within(dialog).getByRole('link', { name: /Send on WhatsApp/ })).toBeInTheDocument();
    expect(called('POST', '/psychosocial/assignments/a1/link')).toBe(true);
  });

  it('F04 without patients.view there is no phone, so the link is copied by hand', async () => {
    routes([sentLink({ id: 'a1', patient_name: 'Wanda W' })]);
    renderAs(<LinksPage />, ['screening.assign'], 'front_desk');
    await screen.findAllByText('Wanda W');
    await userEvent.click(within(rowFor('Wanda W')).getByRole('button', { name: /Send new link/ }));
    const dialog = await screen.findByRole('dialog', { name: 'New link' });
    expect(within(dialog).getByText(/No mobile number on file/)).toBeInTheDocument();
    expect(called('GET', `/patients/${PATIENT_ID}`)).toBe(false);
  });
});
