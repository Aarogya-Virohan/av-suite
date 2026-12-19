// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { calls, setRoutes, type Ctx } from './fake-api';
import { nav } from './next-mock';
import { installHindi, localeFile, registryFile } from './i18n-fixture';
import { testing } from '@/lib/i18n/runtime';
import { CAPS, renderAs } from './harness';
import ReportPage from '@/app/report/[token]/page';
import ScreenerPage from '@/app/screener/[token]/page';
import { SupportCard, telNumber } from '@/components/screening/SupportCard';
import { ShareWithPatient } from '@/components/screening/ShareReport';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const A =
  'Support is always available to you. For any question, or if you do not feel well, please contact your healthcare provider at Sunrise Physio, +91 98765 43210. If you would like to talk to someone at any time, Tele-MANAS (14416) is a free mental health helpline, open 24 hours. In an emergency, call 112.';
const A2 =
  'Support is always available to you. For any question, or if you do not feel well, please contact your healthcare provider at Sunrise Physio. If you would like to talk to someone at any time, Tele-MANAS (14416) is a free mental health helpline, open 24 hours. In an emergency, call 112.';
const B =
  'Try these simple activities to relax and rebuild your focus: slow, deep breathing; a few minutes of mindfulness; noticing your thoughts and feelings without judging them';
// Old card texts, built in pieces so a repo search for the removed sentences finds none.
const OLD = new RegExp([["You don't have", 'to face it alone'].join(' '), 'Need support now', '1-800', 'tough time'].join('|'));

beforeEach(() => {
  installHindi();
  window.localStorage.clear();
  window.localStorage.setItem('av-patient-language', 'en');
  nav.params = { token: 'tok' };
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const hrefs = (root: HTMLElement) => within(root).getAllByRole('link').map((a) => a.getAttribute('href'));

describe('support card', () => {
  it('phone present: message A, clinic first, helpline second, 112 last', () => {
    render(<SupportCard lang="en" clinic="Sunrise Physio" phone="+91 98765 43210" />);
    const card = screen.getByTestId('support-card');
    expect(card).toHaveTextContent(A);
    expect(hrefs(card)).toEqual(['tel:+919876543210', 'tel:14416', 'tel:112']);
    expect(card).not.toHaveTextContent(OLD);
    expect(card).not.toHaveTextContent(B);
  });

  it('phone empty: message A2 and no clinic button', () => {
    render(<SupportCard lang="en" clinic="Sunrise Physio" phone={null} />);
    const card = screen.getByTestId('support-card');
    expect(card).toHaveTextContent(A2);
    expect(hrefs(card)).toEqual(['tel:14416', 'tel:112']);
  });

  it('phone unusable: message A2 and no clinic button', () => {
    render(<SupportCard lang="en" clinic="Sunrise Physio" phone="call us" />);
    expect(screen.getByTestId('support-card')).toHaveTextContent(A2);
    expect(hrefs(screen.getByTestId('support-card'))).toEqual(['tel:14416', 'tel:112']);
  });

  it('the tel: link keeps only digits and a leading +', () => {
    expect(telNumber('+91 98765-43210')).toBe('+919876543210');
    expect(telNumber('011 2345 6789')).toBe('01123456789');
    expect(telNumber('98+76;javascript:1')).toBeNull();
    expect(telNumber('12345')).toBeNull();
    expect(telNumber('1234567890123456')).toBeNull();
  });

  it('spaced phone: shown with spaces on one line, the tel: link has digits only', () => {
    render(<SupportCard lang="en" clinic="Sunrise Physio" phone="+91 98765 43210" />);
    const number = screen.getByTestId('support-phone');
    expect(number.textContent).toBe('+91 98765 43210');
    expect(number).toHaveClass('whitespace-nowrap');
    expect(screen.getByRole('link', { name: 'Call your clinic' })).toHaveAttribute('href', 'tel:+919876543210');
  });

  it('left to right languages get no isolation characters', () => {
    render(<SupportCard lang="en" clinic="Sunrise Physio" phone="+91 98765 43210" />);
    expect(screen.getByTestId('support-card').textContent).not.toMatch(/[\u2066-\u2069]/);
  });

  it.each(['ur', 'ar'])('right to left (%s): the number and the clinic name are isolated', (code) => {
    const info = registryFile.languages.filter((l) => l.code === code);
    installHindi(info);
    for (const area of ['screener', 'report']) testing.setTexts(code, area, localeFile(code, area));
    render(<SupportCard lang={code} clinic="Sunrise Physio" phone="+91 98765 43210" />);
    expect(screen.getByTestId('support-phone').textContent).toBe('\u2066+91 98765 43210\u2069');
    const text = screen.getByTestId('support-card').textContent!;
    expect(text).toContain('\u2068Sunrise Physio\u2069');
    expect(text).toContain('14416');
    expect(screen.getByRole('link', { name: localeFile(code, 'screener')['support.callClinic'] })).toHaveAttribute(
      'href',
      'tel:+919876543210',
    );
  });

  it('button labels are at most 24 characters', () => {
    render(<SupportCard lang="en" clinic="Sunrise Physio" phone="+91 98765 43210" />);
    for (const a of screen.getAllByRole('link')) expect(a.textContent!.trim().length).toBeLessThanOrEqual(24);
  });

  it('Hindi: the Hindi message with the clinic and phone filled in', () => {
    render(<SupportCard lang="hi" clinic="Sunrise Physio" phone="+91 98765 43210" />);
    const card = screen.getByTestId('support-card');
    expect(card).toHaveTextContent('Sunrise Physio');
    expect(card).toHaveTextContent('Sunrise Physio में अपने फ़िज़ियोथेरेपिस्ट से +91 98765 43210 पर संपर्क करें।');
    expect(card).toHaveTextContent('टेली-मानस (14416)');
    expect(card).toHaveTextContent('112');
  });
});

const option = (v: number) => ({ value: v, label: `opt ${v}` });
const phq9 = {
  id: 'phq9',
  version: '1',
  short_name: 'PHQ-9',
  name: 'PHQ-9',
  instructions: 'i',
  options: [0, 1, 2, 3].map(option),
  items: [
    { id: 'phq9_9', number: 9, text: 'question nine', scored: true, options: null },
    { id: 'phq9_10', number: 10, text: 'difficulty', scored: false, options: null },
  ],
  licence_note: 'Licence line of the questionnaire',
  language: 'en',
};

function screenerRoutes(opts: { answers?: Record<string, number>; flag?: boolean; answerFlag?: boolean; phone?: string | null }) {
  return {
    'GET /screener/tok': {
      clinic_name: 'Sunrise Physio',
      expires_at: '2026-12-30T10:00:00Z',
      consent: { required: false, text_version: 'v', title: 't', paragraphs: ['p'], language: 'en' },
      questionnaires: [{ instrument: phq9, status: opts.answers ? 'in_progress' : 'pending', answers: opts.answers ?? {} }],
      current_instrument_id: 'phq9',
      preferred_language: null,
      clinic_phone: opts.phone === undefined ? '+91 98765 43210' : opts.phone,
      show_support_contacts: opts.flag ?? false,
    },
    'POST /screener/tok/answers': ({ body }: Ctx) => ({
      instrument_id: 'phq9',
      answered_count: 1,
      total_items: 2,
      next_item_id: 'phq9_10',
      ready_to_submit: true,
      show_support_contacts: opts.answerFlag ?? (body as { value: number }).value >= 1,
    }),
    'POST /screener/tok/submit': {
      instrument_id: 'phq9',
      assignment_complete: true,
      next_instrument_id: null,
      show_referral_message: false,
      show_support_contacts: opts.answerFlag ?? false,
    },
  };
}

describe('screener page', () => {
  it('a question 9 answer of 1 shows the card from the next screen on, from the answer call', async () => {
    setRoutes(screenerRoutes({}));
    const user = userEvent.setup();
    render(<ScreenerPage />);
    await user.click(await screen.findByRole('button', { name: 'Start' }));
    await screen.findByText('question nine');
    expect(screen.queryByTestId('support-card')).toBeNull();
    await user.click(screen.getByRole('radio', { name: 'opt 1' }));
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('difficulty');
    const card = await screen.findByTestId('support-card');
    expect(card).toHaveTextContent(A);
    // the card never says why it is shown
    expect(card).not.toHaveTextContent(/answer|score|question 9/i);
  });

  it('on the optional question the card is above the question, and the page scrolls to the top once', async () => {
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    setRoutes(screenerRoutes({}));
    const user = userEvent.setup();
    render(<ScreenerPage />);
    await user.click(await screen.findByRole('button', { name: 'Start' }));
    await user.click(await screen.findByRole('radio', { name: 'opt 1' }));
    await user.click(screen.getByRole('button', { name: 'Next' }));
    const card = await screen.findByTestId('support-card');
    const heading = screen.getByRole('heading', { name: 'difficulty' });
    expect(card.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(1));
    expect(scroll).toHaveBeenCalledWith({ top: 0 });
    // the licence line is in the page flow, not in the sticky button bar
    const licence = screen.getByTestId('licence-note');
    expect(licence.closest('.sticky')).toBeNull();
  });

  it('on a scored question (GAD-7 after PHQ-9) the card stays below the buttons, with no scroll', async () => {
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    const gad7 = { ...phq9, id: 'gad7', short_name: 'GAD-7', name: 'GAD-7', items: [{ id: 'gad7_1', number: 1, text: 'gad one', scored: true, options: null }] };
    const routes = screenerRoutes({ answers: { phq9_9: 2 }, flag: true });
    const page = routes['GET /screener/tok'] as Record<string, unknown>;
    page.questionnaires = [
      { instrument: phq9, status: 'completed', answers: { phq9_9: 2, phq9_10: 0 } },
      { instrument: gad7, status: 'pending', answers: {} },
    ];
    page.current_instrument_id = 'gad7';
    setRoutes(routes);
    const user = userEvent.setup();
    render(<ScreenerPage />);
    const start = await screen.findByRole('button', { name: 'Start' }).catch(() => null);
    if (start) await user.click(start);
    const heading = await screen.findByRole('heading', { name: 'gad one' });
    const card = screen.getByTestId('support-card');
    const next = screen.getByRole('button', { name: /Next|Finish/ });
    expect(heading.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(next.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const licence = screen.getByTestId('licence-note');
    expect(licence.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(licence.closest('.sticky')).toBeNull();
    expect(scroll).not.toHaveBeenCalled();
  });

  it('a question 9 answer of 0 does not show the card before the end', async () => {
    setRoutes(screenerRoutes({}));
    const user = userEvent.setup();
    render(<ScreenerPage />);
    await user.click(await screen.findByRole('button', { name: 'Start' }));
    await user.click(await screen.findByRole('radio', { name: 'opt 0' }));
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('difficulty');
    await waitFor(() => expect(calls.some((c) => c.path === '/screener/tok/answers')).toBe(true));
    expect(screen.queryByTestId('support-card')).toBeNull();
  });

  it('after a reload the flag from the server keeps the card on the question screen', async () => {
    setRoutes(screenerRoutes({ answers: { phq9_9: 2 }, flag: true }));
    render(<ScreenerPage />);
    await screen.findByText('difficulty');
    expect(screen.getByTestId('support-card')).toHaveTextContent(A);
  });

  it('the same message at the end for a low score as for a high score', async () => {
    for (const flag of [false, true]) {
      setRoutes(screenerRoutes({ answers: { phq9_9: flag ? 3 : 0 }, flag, answerFlag: flag }));
      const user = userEvent.setup();
      const view = render(<ScreenerPage />);
      await user.click(await screen.findByRole('button', { name: 'Skip this question' }));
      await user.click(await screen.findByRole('button', { name: 'Send answers' }));
      expect(await screen.findByTestId('support-card')).toHaveTextContent(A);
      expect(screen.getAllByTestId('support-card')).toHaveLength(1);
      view.unmount();
    }
  });

  it('no clinic phone: the end screen uses the no-phone message', async () => {
    setRoutes(screenerRoutes({ answers: { phq9_9: 0 }, phone: null }));
    const user = userEvent.setup();
    render(<ScreenerPage />);
    await user.click(await screen.findByRole('button', { name: 'Skip this question' }));
    await user.click(await screen.findByRole('button', { name: 'Send answers' }));
    expect(await screen.findByTestId('support-card')).toHaveTextContent(A2);
  });

  it('the licence line shows as a small footer line on the question screens', async () => {
    setRoutes(screenerRoutes({ answers: { phq9_9: 0 } }));
    render(<ScreenerPage />);
    expect(await screen.findByTestId('licence-note')).toHaveTextContent('Licence line of the questionnaire');
  });
});

describe('report page', () => {
  it('shows the support message, then the activities, and none of the old help text', async () => {
    setRoutes({
      'GET /screener/report/tok': { clinic_name: 'Sunrise Physio', needs_birth_year: false, preferred_language: null },
      'POST /screener/report/tok/open': {
        clinic_name: 'Sunrise Physio',
        provider_name: 'Dr Neha',
        shared_on: '2026-12-16T10:00:00Z',
        advice: null,
        summary: [],
        resources: [],
        clinic_phone: '+91 98765 43210',
      },
    });
    render(<ReportPage />);
    const card = await screen.findByTestId('support-card');
    expect(card).toHaveTextContent(A);
    expect(card.textContent!.indexOf(B)).toBeGreaterThan(card.textContent!.indexOf('call 112.'));
    expect(document.body).not.toHaveTextContent(/If you ever need to talk to someone/);
  });
});

describe('share form', () => {
  it('the tick is not preselected, the button stays disabled without it, and the request sends it', async () => {
    setRoutes({
      'GET /psychosocial/share-options': { resources: [], advice_chips: [], advice_max: 4000, custom_links_max: 3 },
      'GET /patients/p1': { id: 'p1', first_name: 'Asha', last_name: 'K', phone: null, preferred_language: null },
      'POST /psychosocial/assignments/a1/share': ({ body }: Ctx) =>
        (body as { explained: boolean }).explained
          ? { share: { id: 's1' }, report_path: '/report/x' }
          : new Error('not explained'),
    });
    const user = userEvent.setup();
    renderAs(<ShareWithPatient assignmentId="a1" patientId="p1" />, CAPS.therapist);
    await user.click(screen.getByRole('button', { name: 'Share with patient' }));
    const tick = await screen.findByRole('checkbox', { name: 'I have explained this result to the patient' });
    expect(tick).not.toBeChecked();
    const send = screen.getByRole('button', { name: 'Create patient link' });
    expect(send).toBeDisabled();
    await user.type(screen.getByLabelText(/Add clinical advice/), 'Walk daily');
    expect(send).toBeDisabled();
    await user.click(tick);
    expect(send).toBeEnabled();
    await user.click(send);
    await waitFor(() => expect(calls.some((c) => c.path === '/psychosocial/assignments/a1/share')).toBe(true));
    const post = calls.find((c) => c.path === '/psychosocial/assignments/a1/share')!;
    expect(post.body).toMatchObject({ explained: true, advice: 'Walk daily' });
  });
});
