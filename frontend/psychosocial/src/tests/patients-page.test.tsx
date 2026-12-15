// @vitest-environment jsdom
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, setRoutes } from './fake-api';
import { patient } from './fixtures';
import PatientsPage from '@/app/(staff)/patients/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const routes = () => setRoutes({ 'GET /patients': [patient] });

describe('Patients page', () => {
  it('F01 Add patient shows for patients.create and opens the form; hidden without it', async () => {
    routes();
    const { unmount } = renderAs(<PatientsPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /Add patient/ }));
    expect(screen.getByRole('dialog', { name: 'Add patient' })).toBeInTheDocument();
    expect(screen.getByLabelText('First name')).toBeInTheDocument();
    unmount();

    routes();
    renderAs(<PatientsPage />, CAPS.viewOnlyPatients);
    await screen.findByText('Ritu Sharma');
    expect(screen.queryByRole('button', { name: /Add patient/ })).toBeNull();
  });

  it('shows the phone number in the readable form', async () => {
    routes();
    renderAs(<PatientsPage />, CAPS.therapist);
    expect(await screen.findByText(/\+91 98765 43210/)).toBeInTheDocument();
  });

  it('F02 Patient search runs for patients.view; without it there is no search and no patient call', async () => {
    routes();
    const { unmount } = renderAs(<PatientsPage />, CAPS.frontDesk);
    await userEvent.type(await screen.findByLabelText('Search patients'), 'Ritu');
    await waitFor(() => expect(called('GET', '/patients?page=1&page_size=50&search=Ritu')).toBe(true));
    unmount();

    routes();
    renderAs(<PatientsPage />, []);
    expect(await screen.findByText(/don't have access to patients/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Search patients')).toBeNull();
    expect(called('GET', '/patients')).toBe(false);
  });
});
