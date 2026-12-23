// @vitest-environment jsdom
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, calls, setRoutes } from './fake-api';
import { nav } from './next-mock';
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
    await waitFor(() => expect(called('GET', '/patients?page=1&page_size=25&sort=display_number&order=asc&search=Ritu')).toBe(true));
    unmount();

    routes();
    renderAs(<PatientsPage />, []);
    expect(await screen.findByText(/don't have access to patients/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Search patients')).toBeNull();
    expect(called('GET', '/patients')).toBe(false);
  });
});

const many = (total: number) => ({ data: [patient], meta: { total, page: 1, page_size: 25 } });
const patientCalls = () => calls.filter((c) => c.method === 'GET' && c.path.startsWith('/patients?')).map((c) => c.path);

describe('Patients page: sort and pages', () => {
  it('asks for 25 in the order users see today, by patient number', async () => {
    setRoutes({ 'GET /patients': many(1) });
    renderAs(<PatientsPage />, CAPS.therapist);
    await screen.findByText('Ritu Sharma');
    expect(patientCalls()).toEqual(['/patients?page=1&page_size=25&sort=display_number&order=asc']);
  });

  it('reads sort, direction and page from the URL', async () => {
    nav.setSearch('sort=name&order=desc&page=2');
    setRoutes({ 'GET /patients': many(60) });
    renderAs(<PatientsPage />, CAPS.therapist);
    await screen.findByText('Ritu Sharma');
    expect(patientCalls()).toEqual(['/patients?page=2&page_size=25&sort=name&order=desc']);
  });

  it('ignores a sort key it does not know', async () => {
    nav.setSearch('sort=password&page=0');
    setRoutes({ 'GET /patients': many(1) });
    renderAs(<PatientsPage />, CAPS.therapist);
    await screen.findByText('Ritu Sharma');
    expect(patientCalls()).toEqual(['/patients?page=1&page_size=25&sort=display_number&order=asc']);
  });

  it('keeps a picked sort in the URL and asks the API for it, back on page 1', async () => {
    nav.setSearch('page=3');
    setRoutes({ 'GET /patients': many(80) });
    renderAs(<PatientsPage />, CAPS.therapist);
    await screen.findByText('Ritu Sharma');
    await userEvent.selectOptions(screen.getByLabelText('Sort by'), 'created');
    await waitFor(() => expect(nav.replace).toHaveBeenLastCalledWith('/?sort=created', { scroll: false }));
    await waitFor(() => expect(called('GET', '/patients?page=1&page_size=25&sort=created&order=desc')).toBe(true));
  });

  it('a new search goes back to page 1 and is kept in the URL', async () => {
    nav.setSearch('page=2');
    setRoutes({ 'GET /patients': many(60) });
    renderAs(<PatientsPage />, CAPS.therapist);
    await userEvent.type(await screen.findByLabelText('Search patients'), 'Ritu');
    await waitFor(() => expect(called('GET', '/patients?page=1&page_size=25&sort=display_number&order=asc&search=Ritu')).toBe(true));
    expect(nav.replace).toHaveBeenLastCalledWith('/?q=Ritu', { scroll: false });
  });

  it('shows the total with previous and next, and moves a page at a time', async () => {
    setRoutes({ 'GET /patients': many(60) });
    renderAs(<PatientsPage />, CAPS.therapist);
    await screen.findByText('Ritu Sharma');
    const bar = screen.getByRole('navigation', { name: 'Patient pages' });
    expect(within(bar).getByText('Showing 1-25 of 60')).toBeInTheDocument();
    expect(within(bar).getByText('Page 1 of 3')).toBeInTheDocument();
    expect(within(bar).getByRole('button', { name: 'Previous page' })).toBeDisabled();
    await userEvent.click(within(bar).getByRole('button', { name: 'Next page' }));
    await waitFor(() => expect(nav.replace).toHaveBeenLastCalledWith('/?page=2', { scroll: false }));
    await waitFor(() => expect(called('GET', '/patients?page=2&page_size=25&sort=display_number&order=asc')).toBe(true));
  });

  it('clears the sort and search with one button', async () => {
    nav.setSearch('sort=name&q=Ritu');
    setRoutes({ 'GET /patients': many(1) });
    renderAs(<PatientsPage />, CAPS.therapist);
    await userEvent.click(await screen.findByRole('button', { name: /Clear \(2\)/ }));
    await waitFor(() => expect(nav.replace).toHaveBeenLastCalledWith('/', { scroll: false }));
  });
});

describe('Patients page: opening a patient while a search is waiting', () => {
  // Longer than the 250 ms pause of the search box.
  const afterThePause = () => new Promise((r) => setTimeout(r, 400));
  const typeSearch = async (value: string) => {
    fireEvent.change(await screen.findByLabelText('Search patients'), { target: { value } });
  };

  it('a click on a patient drops the search update, which would cancel the navigation', async () => {
    setRoutes({ 'GET /patients': many(1) });
    renderAs(<PatientsPage />, CAPS.therapist);
    const link = await screen.findByRole('link', { name: /Ritu Sharma/ });
    await typeSearch('Ritu');
    fireEvent.click(link);
    await afterThePause();
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it.each(['ctrlKey', 'metaKey'])('a click with %s opens a new tab and the search here goes on', async (key) => {
    setRoutes({ 'GET /patients': many(1) });
    renderAs(<PatientsPage />, CAPS.therapist);
    const link = await screen.findByRole('link', { name: /Ritu Sharma/ });
    await typeSearch('Ritu');
    fireEvent.click(link, { [key]: true });
    await waitFor(() => expect(nav.replace).toHaveBeenLastCalledWith('/?q=Ritu', { scroll: false }));
  });

  it('typing again after the click searches as usual', async () => {
    setRoutes({ 'GET /patients': many(1) });
    renderAs(<PatientsPage />, CAPS.therapist);
    const link = await screen.findByRole('link', { name: /Ritu Sharma/ });
    await typeSearch('Ritu');
    fireEvent.click(link);
    await typeSearch('Ritu S');
    await waitFor(() => expect(nav.replace).toHaveBeenLastCalledWith('/?q=Ritu+S', { scroll: false }));
  });
});
