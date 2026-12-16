'use client';

import { useCallback, useEffect, useState } from 'react';
import { DEFAULT_LANG, browserLang, supportedLang, type Lang } from './index';

/**
 * The patient's language on the public pages.
 *
 * Start value: the language the patient saved on the patient form, else the
 * browser's language, else English. A pick on the toggle wins over all of
 * them, is kept in this browser while the patient moves between the pages and
 * after a reload, and is never sent to the clinic or written to the patient
 * record. Pages with no patient (a bad link) only have the first two.
 */
const STORAGE_KEY = 'av-patient-language';

function readStored(): Lang | null {
  try {
    return supportedLang(window.localStorage.getItem(STORAGE_KEY));
  } catch {
    return null;
  }
}

function writeStored(lang: Lang) {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // Private browsing or storage off: the pick lasts until the page closes.
  }
}

export function usePatientLanguage() {
  const [explicit, setExplicit] = useState<Lang | null>(null);
  const [saved, setSaved] = useState<Lang | null>(null);
  const [browser, setBrowser] = useState<Lang | null>(null);
  const [ready, setReady] = useState(false);

  // The pick kept in this browser can only be read after the page has mounted (no storage on the server).
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect */
    setExplicit(readStored());
    setBrowser(browserLang(navigator.languages?.length ? navigator.languages : [navigator.language]));
    setReady(true);
    /* eslint-enable react-hooks/set-state-in-effect */
  }, []);

  const lang: Lang = explicit ?? saved ?? browser ?? DEFAULT_LANG;

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const choose = useCallback((next: Lang) => {
    setExplicit(next);
    writeStored(next);
  }, []);

  /** The language code the server sent with the page: the patient's saved language. */
  const adopt = useCallback((code: string | null | undefined) => setSaved(supportedLang(code)), []);

  return { lang, explicit, saved, browser, ready, choose, adopt };
}
