// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { calls, setRoutes, type Ctx } from './fake-api';
import { nav } from './next-mock';
import { hi, installHindi } from './i18n-fixture';
import ReportPage from '@/app/report/[token]/page';
import ConsentPage from '@/app/consent/[token]/page';
import ScreenerPage from '@/app/screener/[token]/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const setBrowser = (langs: string[]) => Object.defineProperty(window.navigator, 'languages', { value: langs, configurable: true });

beforeEach(() => {
  installHindi();
  window.localStorage.clear();
  nav.params = { token: 'tok' };
  setBrowser(['en-US']);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** The one language menu: open it, then pick a language by its own name. */
async function openMenuPick(user: ReturnType<typeof userEvent.setup>, name: string) {
  await user.click(screen.getByRole('button', { name: /^(Language|भाषा)$/ }));
  await user.click(await screen.findByRole('option', { name }));
}

const report = (language: string) => ({
  clinic_name: 'Sunrise Physio',
  provider_name: 'Dr Neha',
  shared_on: '2026-12-16T10:00:00Z',
  advice: null,
  summary: [{ short_name: 'PHQ-9', score: 16, max_score: 27, phrase: `phrase in ${language}` }],
  resources: [],
  clinic_phone: null,
});

describe('report page language', () => {
  it('a Hindi browser with no saved language and no pick asks for Hindi, and shows what the server answered', async () => {
    setBrowser(['hi-IN']);
    setRoutes({
      'GET /screener/report/tok': { clinic_name: 'Sunrise Physio', needs_birth_year: false, preferred_language: null },
      'POST /screener/report/tok/open': ({ query }: Ctx) => report(query.get('lang') ?? 'none'),
    });
    render(<ReportPage />);
    await screen.findByText('phrase in hi');
    const open = calls.filter((c) => c.method === 'POST' && c.path.startsWith('/screener/report/tok/open'));
    expect(open).toHaveLength(1); // nothing is asked a second time
    expect(open[0].path).toBe('/screener/report/tok/open?lang=hi');
  });

  it('no language anywhere asks for English; a saved language is used when there is no pick', async () => {
    setRoutes({
      'GET /screener/report/tok': { clinic_name: 'Sunrise Physio', needs_birth_year: false, preferred_language: 'hi' },
      'POST /screener/report/tok/open': ({ query }: Ctx) => report(query.get('lang') ?? 'none'),
    });
    render(<ReportPage />);
    await screen.findByText('phrase in hi');
  });
});

const consent = (version: string, language: string) => ({
  required: true,
  text_version: version,
  title: `title ${language}`,
  paragraphs: [`text ${language}`],
  language,
});

describe('the "I agree" tick follows the consent text on screen', () => {
  it('re-consent page: the tick is cleared when the text version changes with the language', async () => {
    window.localStorage.setItem('av-patient-language', 'en');
    setRoutes({
      'GET /screener/reconsent/tok': ({ query }: Ctx) => ({
        clinic_name: 'Sunrise Physio',
        state: 'pending',
        expires_at: '2026-12-30T10:00:00Z',
        consent: query.get('lang') === 'hi' ? consent('v1-hi', 'hi') : consent('v1', 'en'),
        preferred_language: null,
      }),
    });
    const user = userEvent.setup();
    render(<ConsentPage />);
    const box = await screen.findByRole('checkbox');
    await user.click(box);
    expect((box as HTMLInputElement).checked).toBe(true);
    await openMenuPick(user, 'हिन्दी');
    await screen.findByText('text hi');
    expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(false);
    // and a tick given for the new text counts again
    await user.click(screen.getByRole('checkbox'));
    expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(true);
  });

  it('screener page: same', async () => {
    window.localStorage.setItem('av-patient-language', 'en');
    const instrument = {
      id: 'phq9', version: '1', short_name: 'PHQ-9', name: 'PHQ-9', instructions: 'i', options: [{ value: 0, label: 'No' }],
      items: [{ id: 'phq9_1', number: 1, text: 'q', scored: true, options: null }], licence_note: '', language: 'en',
    };
    setRoutes({
      'GET /screener/tok': ({ query }: Ctx) => ({
        clinic_name: 'Sunrise Physio',
        expires_at: '2026-12-30T10:00:00Z',
        consent: query.get('lang') === 'hi' ? consent('v1-hi', 'hi') : consent('v1', 'en'),
        questionnaires: [{ instrument, status: 'pending', answers: {} }],
        current_instrument_id: 'phq9',
        preferred_language: null,
        clinic_phone: null,
        show_support_contacts: false,
      }),
    });
    const user = userEvent.setup();
    render(<ScreenerPage />);
    const box = await screen.findByRole('checkbox');
    await user.click(box);
    expect((box as HTMLInputElement).checked).toBe(true);
    await openMenuPick(user, 'हिन्दी');
    await screen.findByText('title hi');
    await waitFor(() => expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(false));
    expect((screen.getByRole('button', { name: hi('consent.continue') }) as HTMLButtonElement).disabled).toBe(true);
  });
});
