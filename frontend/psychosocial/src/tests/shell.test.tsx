// @vitest-environment jsdom
import { act, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, setRoutes } from './fake-api';
import { nav } from './next-mock';
import { linkRequest, priority } from './fixtures';
import { StaffShell } from '@/components/staff/StaffShell';
import { SuspendedScreen } from '@/components/SuspendedScreen';
import { clearSuspended, reportSuspended } from '@/lib/suspended';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);
vi.mock('@/lib/hub', async (orig) => ({ ...(await orig<typeof import('@/lib/hub')>()), toolUrl: () => '/crm' }));

const routes = (reqs = 0, prio = 0) =>
  setRoutes({
    'GET /psychosocial/link-requests': Array.from({ length: reqs }, (_, i) => linkRequest({ id: `r${i}` })),
    'GET /psychosocial/priority': Array.from({ length: prio }, (_, i) => priority({ session_id: `s${i}` })),
  });

const main = () => screen.getByRole('navigation', { name: 'Main', hidden: true });
const labels = () => within(main()).getAllByRole('link').map((a) => a.getAttribute('data-nav') ?? a.textContent?.replace(/\d+.*$/, '').trim());

beforeEach(() => {
  nav.path = '/patients';
  routes();
});

describe('Navigation', () => {
  it('F38 shows Patients, To review, Links, Clinic stats, Settings in order, each with its own capability', () => {
    const all = [...CAPS.therapist, 'screening.aggregates', 'screening.configure'];
    renderAs(<StaffShell>x</StaffShell>, all);
    expect(labels().slice(0, 5)).toEqual(['Patients', 'To review', 'Links', 'Clinic stats', 'Settings']);
  });

  it('F38 a provider sees Patients, To review, Links; admin sees Patients, Links, Clinic stats, Settings; front desk Patients, Links', () => {
    const t = renderAs(<StaffShell>x</StaffShell>, CAPS.therapist);
    expect(labels()).toEqual(['Patients', 'To review', 'Links']);
    t.unmount();
    const a = renderAs(<StaffShell>x</StaffShell>, CAPS.admin, 'admin');
    expect(labels().filter((l) => l !== 'Manage access in CRM')).toEqual(['Patients', 'Links', 'Clinic stats', 'Settings']);
    a.unmount();
    renderAs(<StaffShell>x</StaffShell>, CAPS.frontDesk, 'front_desk');
    expect(labels()).toEqual(['Patients', 'Links']);
    expect(screen.queryByRole('link', { name: /To review/ })).toBeNull();
  });

  it('F38 the old names are gone', () => {
    renderAs(<StaffShell>x</StaffShell>, [...CAPS.therapist, 'screening.aggregates']);
    for (const old of ['Screenings', 'Sent links', 'Reports']) expect(within(main()).queryByText(old)).toBeNull();
  });

  it('F15 To review shows how many results wait, from the priority list; nothing for staff without screening.view', async () => {
    routes(0, 3);
    const t = renderAs(<StaffShell>x</StaffShell>, CAPS.therapist);
    const link = within(main()).getByRole('link', { name: /To review/ });
    await waitFor(() => expect(link).toHaveTextContent('3'));
    t.unmount();

    routes(0, 3);
    renderAs(<StaffShell>x</StaffShell>, CAPS.admin, 'admin');
    await waitFor(() => expect(called('GET', '/psychosocial/link-requests')).toBe(true));
    expect(called('GET', '/psychosocial/priority')).toBe(false);
  });

  it('F15 no count when nothing is waiting', async () => {
    routes(0, 0);
    renderAs(<StaffShell>x</StaffShell>, CAPS.therapist);
    await waitFor(() => expect(called('GET', '/psychosocial/priority')).toBe(true));
    expect(within(main()).getByRole('link', { name: 'To review' })).toBeInTheDocument();
  });

  it('F34 Links keeps the count of waiting link requests', async () => {
    routes(2, 0);
    renderAs(<StaffShell>x</StaffShell>, CAPS.frontDesk, 'front_desk');
    const link = within(main()).getByRole('link', { name: /Links/ });
    await waitFor(() => expect(link).toHaveTextContent('2'));
    expect(link).toHaveTextContent(/new link requests/);
  });

  it('F35 Manage access in CRM shows for permissions.edit only', () => {
    const a = renderAs(<StaffShell>x</StaffShell>, CAPS.admin, 'admin');
    expect(within(main()).getByTestId('manage-access-in-crm')).toBeInTheDocument();
    a.unmount();
    renderAs(<StaffShell>x</StaffShell>, CAPS.therapist);
    expect(within(main()).queryByTestId('manage-access-in-crm')).toBeNull();
  });

  it('F31 Back to CRM is in the bar', () => {
    renderAs(<StaffShell>x</StaffShell>, CAPS.therapist);
    expect(screen.getAllByTestId('back-to-crm')[0]).toHaveAttribute('href', '/crm');
  });

  it('F38 marks the open item, including a patient or result page under it', () => {
    nav.path = '/sessions/abc';
    renderAs(<StaffShell>x</StaffShell>, CAPS.therapist);
    expect(within(main()).getByRole('link', { name: /To review/ })).toHaveAttribute('aria-current', 'page');
    expect(within(main()).getByRole('link', { name: 'Patients' })).not.toHaveAttribute('aria-current');
  });
});

describe('Suspended screen', () => {
  it('F33 shows only while the clinic is paused', async () => {
    const { container } = renderAs(<SuspendedScreen />, []);
    expect(container.querySelector('[data-testid="suspended-screen"]')).toBeNull();
    act(() => reportSuspended({ level: 'clinic' }));
    expect(await screen.findByTestId('suspended-screen')).toBeInTheDocument();
    act(() => clearSuspended());
    await waitFor(() => expect(screen.queryByTestId('suspended-screen')).toBeNull());
  });
});
