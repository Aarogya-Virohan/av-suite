// @vitest-environment jsdom
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { renderAs } from './harness';
import { called, setRoutes } from './fake-api';
import { nav } from './next-mock';
import ScreenerPage from '@/app/screener/[token]/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const items = [
  { id: 'phq9_1', number: 1, text: 'Little interest', scored: true, options: null },
  { id: 'phq9_10', number: 10, text: 'How difficult', scored: false, options: null },
];
function routes(answers: Record<string, number>, required = false) {
  setRoutes({
    'GET /screener/tok': {
      clinic_name: 'Sunrise Physio', expires_at: '2026-12-31T10:00:00Z', preferred_language: null,
      consent: { required, text_version: 'v1', title: 'Before you start', paragraphs: ['Text'], language: 'en' },
      questionnaires: [{
        instrument: { id: 'phq9', version: '1', short_name: 'PHQ-9', name: 'PHQ-9', instructions: 'In the last 2 weeks', options: [{ value: 0, label: 'Not at all' }], items, licence_note: null, language: 'en' },
        status: 'in_progress', answers,
      }],
      current_instrument_id: 'phq9', clinic_phone: null, show_support_contacts: false,
    },
    'POST /screener/tok/withdraw': { consent: 'withdrawn' },
  });
}
beforeEach(() => {
  nav.params = { token: 'tok' };
});

it('LIVE-E2: the buttons of the last question follow the answers and do not float over them', async () => {
  routes({ phq9_1: 0 });
  renderAs(<ScreenerPage />, []);
  await screen.findByRole('heading', { name: 'How difficult' });
  expect(screen.getByTestId('question-buttons')).not.toHaveClass('sticky');
  expect(screen.getByRole('button', { name: 'Finish' })).toBeInTheDocument();
});

it('S-withdraw-words: before any consent the patient is asked about taking part, not about withdrawing', async () => {
  routes({}, true);
  renderAs(<ScreenerPage />, []);
  fireEvent.click(await screen.findByRole('button', { name: "I don't want to take part" }));
  const box = screen.getByRole('alertdialog', { name: "I don't want to take part" });
  expect(box).not.toHaveTextContent(/withdraw|consent/i);
  expect(within(box).getByRole('button', { name: 'Keep going' })).toHaveFocus();
  expect(called('POST', '/screener/tok/withdraw')).toBe(false);
  fireEvent.click(within(box).getByRole('button', { name: "I don't want to take part" }));
  expect(await screen.findByRole('heading', { name: 'Your choice is saved' })).toBeInTheDocument();
  expect(screen.queryByText(/withdrawn/)).toBeNull();
});

it('S-withdraw-words: after consent the words stay as they were', async () => {
  routes({ phq9_1: 0 });
  renderAs(<ScreenerPage />, []);
  fireEvent.click(await screen.findByRole('button', { name: 'Withdraw my consent' }));
  const box = screen.getByRole('alertdialog', { name: 'Withdraw your consent?' });
  fireEvent.click(within(box).getByRole('button', { name: 'Withdraw' }));
  await waitFor(() => expect(screen.getByRole('heading', { name: 'Your consent has been withdrawn' })).toBeInTheDocument());
});
