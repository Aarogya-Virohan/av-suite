// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import enScreener from './en/screener.json';
import enReport from './en/report.json';
import enWhatsapp from './en/whatsapp.json';
import { around, dateText, supportedLang, t, tp } from './index';
import { pluralCategory, registerEnglish, testing, text } from './runtime';
import { installHindi, localeFile, registryFile } from '@/tests/i18n-fixture';
import { usePatientLanguage } from './use-language';
import { errorCopy } from '@/components/screening/public';
import { PATIENT_TITLES } from '@/lib/severity';
import { linkReopenedMessage, reconsentMessage, reportMessage, screenerMessage } from '@/lib/whatsapp';

const en: Record<string, string> = { ...enScreener, ...enReport, ...enWhatsapp };
const hi: Record<string, string> = { ...localeFile('hi', 'screener'), ...localeFile('hi', 'report'), ...localeFile('hi', 'whatsapp') };

beforeEach(() => installHindi());

const placeholders = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join(',');

describe('dictionaries', () => {
  it('every Hindi key exists in English, with the same placeholders, and none is blank', () => {
    for (const [key, value] of Object.entries(hi)) {
      expect(key in en || key.replace(/\.(zero|one|two|few|many)$/, '.other') in en, `${key} is not an English key`).toBe(true);
      expect(String(value).trim(), `${key} is blank`).not.toBe('');
      expect(placeholders(String(value)), key).toBe(placeholders((en as Record<string, string>)[key]));
    }
  });

  it('a missing or blank key shows the English text for that key only', () => {
    expect(t('hi', 'support.call')).toBe(hi['support.call'] ?? en['support.call']);
    testing.setTexts('hi', 'screener', { 'err.fallback.title': '   ' });
    expect(t('hi', 'err.fallback.title')).toBe(en['err.fallback.title']);
    expect(t('hi', 'err.fallback.body')).toBe(hi['err.fallback.body']);
    // a key the language never had (a private test text, English only)
    registerEnglish({ 'test.onlyInEnglish': 'A text only English has' });
    expect(hi['test.onlyInEnglish']).toBeUndefined();
    expect(text('hi', 'test.onlyInEnglish')).toBe('A text only English has');
  });

  it('an unknown language is English', () => {
    expect(t('xx', 'report.open')).toBe('Open my report');
    expect(t(null, 'report.open')).toBe('Open my report');
  });

  it('English titles equal the ones the questionnaires always showed', () => {
    for (const id of ['phq9', 'gad7'] as const) {
      expect(t('en', `${id}.title`)).toBe(PATIENT_TITLES[id].title);
      expect(t('en', `${id}.blurb`)).toBe(PATIENT_TITLES[id].blurb);
    }
  });

  it('English error texts are word for word the old ones', () => {
    expect(errorCopy('en', 'LINK_NOT_FOUND')).toEqual({
      title: 'This link is not valid',
      body: 'Please check that you opened the full link, or ask the clinic for a new one.',
    });
    expect(errorCopy('en', 'ALREADY_COMPLETED')).toEqual({ title: 'Your answers have been received. Thank you.', body: '' });
    expect(errorCopy('en', 'NETWORK').body).toBe('Please check your internet connection and try again. Any answers already sent are saved.');
    expect(errorCopy('en', 'CONSENT_TEXT_CHANGED', { consent: true })).toEqual({
      title: 'The text has been updated',
      body: 'Please reload this page and read it again.',
    });
    expect(errorCopy('en', 'LINK_LOCKED', { report: true }).title).toBe('This link is locked');
    expect(errorCopy('en', 'SOMETHING_NEW').title).toBe('Something went wrong');
  });

  it('every error code the pages know has Hindi copy', () => {
    for (const code of ['LINK_NOT_FOUND', 'LINK_EXPIRED', 'LINK_CANCELLED', 'ALREADY_COMPLETED', 'ALREADY_ANSWERED', 'SCREENING_UNAVAILABLE', 'RATE_LIMITED', 'NETWORK']) {
      expect(errorCopy('hi', code).title, code).not.toBe(errorCopy('en', code).title);
    }
  });

  it('patient copy avoids the words the product never uses', () => {
    const banned = /\b(draft|pending approval|unapproved|awaiting review|unverified|risky|danger|warning|fatal|denied|expired)\b/i;
    // 'support.emergency' is the existing English sentence, kept word for word (the spec fixes English as it was).
    for (const [key, value] of Object.entries(en)) {
      if (key === 'support.emergency') continue;
      expect(value, key).not.toMatch(banned);
    }
    for (const [key, value] of Object.entries(hi)) expect(value, key).not.toMatch(banned);
  });

  it('around splits at a placeholder', () => {
    expect(around('a {link} b', 'link')).toEqual(['a ', ' b']);
    expect(around('plain', 'link')).toEqual(['plain', '']);
  });

  it('language codes are read from browser tags', () => {
    expect(supportedLang('hi-IN')).toBe('hi');
    expect(supportedLang('fr')).toBeNull(); // not offered (only English and Hindi are live)
    expect(supportedLang('zz')).toBeNull();
  });

  it('English dates keep the format staff already see', () => {
    expect(dateText('en', '2026-12-09T10:00:00Z')).toMatch(/2026/);
    expect(dateText('hi', '')).toBe('');
    expect(dateText('hi', '2026-12-09T10:00:00Z')).toMatch(/2026|२०२६/);
  });
});

describe('registry date locales', () => {
  it('every language writes dates with the digits 0-9, like the other numbers on the pages', () => {
    for (const language of registryFile.languages) {
      const format = new Intl.DateTimeFormat(language.date_locale, { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
      expect(format.resolvedOptions().numberingSystem, language.code).toBe('latn');
      expect(format.format(new Date('2026-12-09T10:05:00Z')), language.code).toMatch(/2026/);
    }
  });

  it('plural rules still work with those locales', () => {
    testing.setRegistry(registryFile.languages);
    for (const language of registryFile.languages) {
      expect(['zero', 'one', 'two', 'few', 'many', 'other'], language.code).toContain(pluralCategory(language.code, 3));
    }
  });
});

describe('plural texts', () => {
  it('English has one text per key and picks the other form', () => {
    expect(tp('en', 'intro.questions', 9, { minutes: 3 })).toBe(en['intro.questions.other'].replace('{count}', '9').replace('{minutes}', '3'));
    expect(tp('en', 'report.wrongYear', 1, { n: 1 })).toBe(en['report.wrongYear.one'].replace('{n}', '1'));
    expect(tp('en', 'report.wrongYear', 3, { n: 3 })).toBe(en['report.wrongYear.other'].replace('{n}', '3'));
  });

  it('a language with more forms (Russian) picks few / many by number; a missing form falls back', () => {
    testing.setRegistry([
      { code: 'en', name: 'English', english_name: 'English', direction: 'ltr', date_locale: 'en-IN', live: true },
      { code: 'ru', name: 'Русский', english_name: 'Russian', direction: 'ltr', date_locale: 'ru-RU', live: false },
    ]);
    testing.setTexts('ru', 'screener', {
      'intro.questions.one': 'ONE {count}',
      'intro.questions.few': 'FEW {count}',
      'intro.questions.many': 'MANY {count}',
      'intro.questions.other': 'OTHER {count}',
    });
    expect(tp('ru', 'intro.questions', 1)).toBe('ONE 1');
    expect(tp('ru', 'intro.questions', 3)).toBe('FEW 3');
    expect(tp('ru', 'intro.questions', 5)).toBe('MANY 5');
    expect(tp('ru', 'intro.questions', 21)).toBe('ONE 21');
    // a form the language file lacks (Arabic-like): other, then English
    testing.setTexts('ru', 'report', { 'report.wrongYear.other': 'X {n}' });
    expect(tp('ru', 'report.wrongYear', 1, { n: 1 })).toBe('X 1');
  });
});

describe('WhatsApp texts', () => {
  const base = { firstName: 'Ritu', clinicName: 'Sunrise Physio', url: 'https://x.test/s/abc', expires: '9 Dec 2026' };

  it('English is word for word what was sent before', () => {
    expect(screenerMessage({ ...base, minutes: 4 })).toBe(
      'Hi Ritu,\n\nSunrise Physio has shared a few short questions about how you have been feeling lately. It takes about 4 minutes and helps us plan your care.\n\nPlease open this link: https://x.test/s/abc\n\nThe link works for 24 hours, until 9 Dec 2026. Your answers are seen only by your healthcare provider.',
    );
    expect(reconsentMessage(base)).toBe(
      "Hi Ritu,\n\nEarlier you chose not to answer Sunrise Physio's short wellbeing questions. If you would like to take part again, you can say so here. If not, you can say no, or simply ignore this message.\n\nPlease open this link: https://x.test/s/abc\n\nThe link works until 9 Dec 2026.",
    );
    expect(reportMessage({ ...base, birthYear: true })).toBe(
      'Hi Ritu,\n\nYour healthcare provider at Sunrise Physio has shared your recent wellness screening report and care notes. Please click here to view it: https://x.test/s/abc\n\nFor your privacy, the page will ask for your year of birth.\n\nThe link works until 9 Dec 2026.',
    );
    expect(linkReopenedMessage(base)).toBe(
      'Hi Ritu,\n\nThe link Sunrise Physio sent you for your questions is working again.\n\nPlease open the same link from our earlier message. It works until 9 Dec 2026.',
    );
  });

  it('Hindi texts keep the name, clinic, link and date, and a blank language is English', () => {
    const hindi = [
      screenerMessage({ ...base, minutes: 4, lang: 'hi' }),
      reconsentMessage({ ...base, lang: 'hi' }),
      reportMessage({ ...base, birthYear: true, lang: 'hi' }),
      linkReopenedMessage({ ...base, lang: 'hi' }),
    ];
    for (const text of hindi) {
      expect(text).toContain('Ritu');
      expect(text).toContain('Sunrise Physio');
      expect(text).toContain('9 Dec 2026');
      expect(text).toMatch(/[ऀ-ॿ]/);
      expect(text).not.toMatch(/\{\w+\}/);
    }
    expect(hindi[0]).toContain('https://x.test/s/abc');
    expect(hindi[2]).toContain('https://x.test/s/abc');
    expect(screenerMessage({ ...base, minutes: 4, lang: undefined })).toBe(screenerMessage({ ...base, minutes: 4, lang: 'en' }));
  });
});

describe('usePatientLanguage', () => {
  const setBrowser = (langs: string[]) => Object.defineProperty(window.navigator, 'languages', { value: langs, configurable: true });
  beforeEach(() => {
    window.localStorage.clear();
    setBrowser(['en-US']);
  });
  afterEach(cleanup);

  it('starts from the saved language, else the browser, else English', async () => {
    const { result } = renderHook(() => usePatientLanguage());
    await waitFor(() => expect(result.current.ready).toBe(true));
    expect(result.current.lang).toBe('en');
    act(() => result.current.adopt('hi'));
    await waitFor(() => expect(result.current.lang).toBe('hi'));
    act(() => result.current.adopt(null));
    await waitFor(() => expect(result.current.lang).toBe('en'));

    setBrowser(['hi-IN']);
    const second = renderHook(() => usePatientLanguage());
    await waitFor(() => expect(second.result.current.lang).toBe('hi'));
    act(() => second.result.current.adopt('en'));
    await waitFor(() => expect(second.result.current.lang).toBe('en')); // saved beats browser
  });

  it('a pick beats the saved language, lasts after a reload and is never sent anywhere', async () => {
    const first = renderHook(() => usePatientLanguage());
    act(() => first.result.current.adopt('hi'));
    await waitFor(() => expect(first.result.current.lang).toBe('hi'));
    act(() => first.result.current.choose('en'));
    await waitFor(() => expect(first.result.current.lang).toBe('en'));
    expect(document.documentElement.lang).toBe('en');
    expect(document.documentElement.dir).toBe('ltr');
    first.unmount();

    const reloaded = renderHook(() => usePatientLanguage());
    await waitFor(() => expect(reloaded.result.current.explicit).toBe('en'));
    act(() => reloaded.result.current.adopt('hi'));
    await waitFor(() => expect(reloaded.result.current.ready).toBe(true));
    expect(reloaded.result.current.lang).toBe('en');
    expect(window.localStorage.getItem('av-patient-language')).toBe('en');
  });

  it('sets lang and dir on the page, right-to-left for a right-to-left language', async () => {
    testing.setRegistry([
      { code: 'en', name: 'English', english_name: 'English', direction: 'ltr', date_locale: 'en-IN', live: true },
      { code: 'ur', name: 'اردو', english_name: 'Urdu', direction: 'rtl', date_locale: 'ur-IN', live: false },
    ]);
    testing.setTexts('ur', 'screener', { 'lang.label': 'زبان' });
    testing.setTexts('ur', 'report', {});
    const { result } = renderHook(() => usePatientLanguage());
    act(() => result.current.choose('ur'));
    await waitFor(() => expect(result.current.lang).toBe('ur'));
    expect(document.documentElement.lang).toBe('ur');
    expect(document.documentElement.dir).toBe('rtl');
    act(() => result.current.choose('en'));
    await waitFor(() => expect(document.documentElement.dir).toBe('ltr'));
  });

  it('ignores a stored value it does not know', async () => {
    window.localStorage.setItem('av-patient-language', 'zz');
    const { result } = renderHook(() => usePatientLanguage());
    await waitFor(() => expect(result.current.ready).toBe(true));
    expect(result.current.explicit).toBeNull();
    expect(result.current.lang).toBe('en');
  });

  it('a language that has no file for one area still shows, with English for that area', async () => {
    testing.reset();
    testing.setRegistry([
      { code: 'en', name: 'English', english_name: 'English', direction: 'ltr', date_locale: 'en-IN', live: true },
      { code: 'ta', name: 'தமிழ்', english_name: 'Tamil', direction: 'ltr', date_locale: 'ta-IN', live: false },
    ]);
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        url.endsWith('/ta/screener')
          ? { ok: true, status: 200, json: async () => ({ 'lang.label': 'TEST-TA' }) }
          : { ok: false, status: 404, json: async () => ({}) },
      ),
    );
    const { result } = renderHook(() => usePatientLanguage());
    act(() => result.current.choose('ta'));
    await waitFor(() => expect(result.current.lang).toBe('ta'));
    expect(t('ta', 'lang.label')).toBe('TEST-TA');
    expect(t('ta', 'report.open')).toBe('Open my report'); // no report file: English
    vi.unstubAllGlobals();
  });

  it('picking the same language again after a failed load tries again', async () => {
    testing.reset();
    testing.setRegistry([
      { code: 'en', name: 'English', english_name: 'English', direction: 'ltr', date_locale: 'en-IN', live: true },
      { code: 'hi', name: 'हिन्दी', english_name: 'Hindi', direction: 'ltr', date_locale: 'hi-IN', live: true },
    ]);
    let working = false;
    const fetchMock = vi.fn(async (url: string) =>
      working
        ? { ok: true, status: 200, json: async () => (url.endsWith('/screener') ? { 'lang.label': 'TEST-HI' } : {}) }
        : { ok: false, status: 500, json: async () => ({}) },
    );
    vi.stubGlobal('fetch', fetchMock);
    const { result } = renderHook(() => usePatientLanguage());
    act(() => result.current.choose('hi'));
    await waitFor(() => expect(result.current.ready).toBe(true));
    expect(result.current.lang).toBe('en');
    const failedCalls = fetchMock.mock.calls.length;
    expect(failedCalls).toBeGreaterThan(0);

    working = true;
    act(() => result.current.choose('hi')); // the same pick again
    await waitFor(() => expect(result.current.lang).toBe('hi'));
    expect(fetchMock.mock.calls.length).toBeGreaterThan(failedCalls);
    expect(t('hi', 'lang.label')).toBe('TEST-HI');
    vi.unstubAllGlobals();
  });

  it('when the texts cannot be loaded the page stays in English', async () => {
    testing.reset();
    testing.setRegistry([
      { code: 'en', name: 'English', english_name: 'English', direction: 'ltr', date_locale: 'en-IN', live: true },
      { code: 'hi', name: 'हिन्दी', english_name: 'Hindi', direction: 'ltr', date_locale: 'hi-IN', live: true },
    ]);
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 500, json: async () => ({}) })));
    const { result } = renderHook(() => usePatientLanguage());
    act(() => result.current.choose('hi'));
    await waitFor(() => expect(result.current.ready).toBe(true));
    expect(result.current.lang).toBe('en');
    vi.unstubAllGlobals();
  });
});
