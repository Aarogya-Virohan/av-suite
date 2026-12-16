// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, cleanup, renderHook } from '@testing-library/react';
import { en } from './en';
import { hi } from './hi';
import { around, browserLang, dateText, supportedLang, t } from './index';
import { usePatientLanguage } from './use-language';
import { errorCopy } from '@/components/screening/public';
import { PATIENT_TITLES } from '@/lib/severity';
import { linkReopenedMessage, reconsentMessage, reportMessage, screenerMessage } from '@/lib/whatsapp';

const placeholders = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join(',');

describe('dictionaries', () => {
  it('every Hindi key exists in English, with the same placeholders, and none is blank', () => {
    for (const [key, value] of Object.entries(hi)) {
      expect(key in en, `${key} is not an English key`).toBe(true);
      expect(String(value).trim(), `${key} is blank`).not.toBe('');
      expect(placeholders(String(value)), key).toBe(placeholders((en as Record<string, string>)[key]));
    }
  });

  it('a missing or blank key shows the English text for that key only', () => {
    expect(t('hi', 'support.call')).toBe(hi['support.call'] ?? en['support.call']);
    const saved = hi['err.fallback.title'];
    (hi as Record<string, string>)['err.fallback.title'] = '   ';
    try {
      expect(t('hi', 'err.fallback.title')).toBe(en['err.fallback.title']);
      expect(t('hi', 'err.fallback.body')).toBe(hi['err.fallback.body']);
    } finally {
      (hi as Record<string, string>)['err.fallback.title'] = saved as string;
    }
  });

  it('an unknown language is English', () => {
    expect(t('xx', 'report.open')).toBe('Open my report');
    expect(t(null, 'report.open')).toBe('Open my report');
  });

  it('English titles equal the ones the questionnaires always showed', () => {
    for (const id of ['phq9', 'gad7', 'dass21'] as const) {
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
    expect(supportedLang('fr')).toBeNull();
    expect(browserLang(['fr-FR', 'hi-IN', 'en'])).toBe('hi');
    expect(browserLang(['fr'])).toBeNull();
  });

  it('English dates keep the format staff already see', () => {
    expect(dateText('en', '2026-12-09T10:00:00Z')).toMatch(/2026/);
    expect(dateText('hi', '')).toBe('');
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

  it('starts from the saved language, else the browser, else English', () => {
    const { result } = renderHook(() => usePatientLanguage());
    expect(result.current.lang).toBe('en');
    act(() => result.current.adopt('hi'));
    expect(result.current.lang).toBe('hi');
    act(() => result.current.adopt(null));
    expect(result.current.lang).toBe('en');

    setBrowser(['hi-IN']);
    const second = renderHook(() => usePatientLanguage());
    expect(second.result.current.lang).toBe('hi');
    act(() => second.result.current.adopt('en'));
    expect(second.result.current.lang).toBe('en'); // saved beats browser
  });

  it('a pick beats the saved language, lasts after a reload and is never sent anywhere', () => {
    const first = renderHook(() => usePatientLanguage());
    act(() => first.result.current.adopt('hi'));
    act(() => first.result.current.choose('en'));
    expect(first.result.current.lang).toBe('en');
    expect(document.documentElement.lang).toBe('en');
    first.unmount();

    const reloaded = renderHook(() => usePatientLanguage());
    expect(reloaded.result.current.explicit).toBe('en');
    act(() => reloaded.result.current.adopt('hi'));
    expect(reloaded.result.current.lang).toBe('en');
    expect(window.localStorage.getItem('av-patient-language')).toBe('en');
  });

  it('ignores a stored value it does not know', () => {
    window.localStorage.setItem('av-patient-language', 'zz');
    const { result } = renderHook(() => usePatientLanguage());
    expect(result.current.explicit).toBeNull();
  });
});
