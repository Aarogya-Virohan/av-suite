/*
 * Patient-page languages, shared by the screener pages and the booking form.
 * (The same file lives in frontend/psychosocial and frontend/crm; a backend test
 * keeps the two copies identical.)
 *
 * English is built into the app, so a page always works, even when the request
 * for another language fails. The registry (which languages exist and how they
 * are written) and the texts of ONE chosen language per area are fetched from
 * the backend and kept in memory. A key a language does not have shows English
 * for that key only. Nothing here lists a language: adding one is data only.
 */
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';

export type Direction = 'ltr' | 'rtl';

export interface LanguageInfo {
  code: string;
  /** The language's own name, shown on the menu. */
  name: string;
  english_name: string;
  direction: Direction;
  date_locale: string;
  live: boolean;
}

export type Texts = Record<string, string>;
export type Vars = Record<string, string | number>;

export const DEFAULT_LANG = 'en';

const BUILT_IN: LanguageInfo = {
  code: 'en',
  name: 'English',
  english_name: 'English',
  direction: 'ltr',
  date_locale: 'en-IN',
  live: true,
};

const API_ROOT = `${(process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/+$/, '')}/api/v1/i18n/public`;

let languages: LanguageInfo[] = [BUILT_IN];
let registryVersion: string | null = null;
let registryState: 'idle' | 'loading' | 'done' | 'failed' = 'idle';
let registryPromise: Promise<void> | null = null;
const english: Texts = {};
const loaded = new Map<string, Texts>();
const requested = new Map<string, Promise<boolean>>();
let revision = 0;
const listeners = new Set<() => void>();

function changed() {
  revision += 1;
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Re-render when the registry or a language's texts arrive. */
export function useI18nRevision(): number {
  return useSyncExternalStore(subscribe, () => revision, () => 0);
}

/** The app registers its built-in English texts of an area (a JSON file) once. */
export function registerEnglish(texts: Texts) {
  Object.assign(english, texts);
}

export function offeredLanguages(): LanguageInfo[] {
  return languages;
}

/** "hi", "hi-IN", "HI_in" -> "hi". Anything that is not a 2-3 letter code -> null. */
export function primaryCode(code: string | null | undefined): string | null {
  if (!code) return null;
  const primary = code.trim().toLowerCase().replace('_', '-').split('-')[0];
  return /^[a-z]{2,3}$/.test(primary) ? primary : null;
}

/** The registry entry for a code, when that language is offered here. */
export function languageInfo(code: string | null | undefined): LanguageInfo | null {
  const primary = primaryCode(code);
  return languages.find((l) => l.code === primary) ?? null;
}

/** The code when that language is offered (English always is); otherwise null. */
export function supportedLang(code: string | null | undefined): string | null {
  return languageInfo(code)?.code ?? null;
}

/** The first of the codes that is offered; null when none is. */
export function firstOffered(codes: readonly (string | null | undefined)[]): string | null {
  for (const code of codes) {
    const found = supportedLang(code);
    if (found) return found;
  }
  return null;
}

export function loadRegistry(): Promise<void> {
  // A failed try may be repeated (a second pick of a language asks again).
  if (registryPromise && registryState !== 'failed') return registryPromise;
  registryState = 'loading';
  registryPromise = fetchJson<{ version?: string; languages?: LanguageInfo[] }>(`${API_ROOT}/registry`)
    .then((body) => {
      const list = (body.languages ?? []).filter((l) => l && typeof l.code === 'string');
      languages = list.some((l) => l.code === DEFAULT_LANG) ? list : [BUILT_IN, ...list];
      registryVersion = body.version ?? null;
      registryState = 'done';
    })
    .catch(() => {
      registryState = 'failed'; // English only; the page still works
    })
    .finally(changed);
  return registryPromise;
}

export function registryFinished(): boolean {
  return registryState === 'done' || registryState === 'failed';
}

class FetchError extends Error {
  constructor(readonly status: number) {
    super(String(status));
  }
}

async function fetchJson<T>(url: string): Promise<T> {
  const signal = typeof AbortSignal !== 'undefined' && 'timeout' in AbortSignal ? AbortSignal.timeout(8000) : undefined;
  const res = await fetch(url, { signal });
  if (!res.ok) throw new FetchError(res.status);
  return (await res.json()) as T;
}

/**
 * Fetches the texts of one language for the given areas (once) and keeps them.
 * Resolves true when the language is ready to show, false when it could not be
 * loaded (the page then stays in English).
 */
export async function loadTexts(code: string, areas: readonly string[]): Promise<boolean> {
  if (code === DEFAULT_LANG) return true;
  await loadRegistry();
  if (!languageInfo(code)) return false;
  const results = await Promise.all(
    areas.map((area) => {
      const id = `${code}/${area}`;
      let pending = requested.get(id);
      if (!pending) {
        pending = fetchJson<Texts>(`${API_ROOT}/${registryVersion ?? 'v'}/${code}/${area}`)
          .then((body) => {
            loaded.set(code, { ...(loaded.get(code) ?? {}), ...body });
            changed();
            return true;
          })
          .catch((err: unknown) => {
            // No file for this area in this language yet: English for the whole area, and that is fine.
            if (err instanceof FetchError && err.status === 404) return true;
            requested.delete(id); // a network problem: a later try may work
            return false;
          });
        requested.set(id, pending);
      }
      return pending;
    }),
  );
  return results.every(Boolean);
}

/** Text for a key. A key missing (or blank) in the language shows in English. */
export function text(code: string | null | undefined, key: string, vars?: Vars): string {
  const own = code && code !== DEFAULT_LANG ? loaded.get(code)?.[key] : undefined;
  const found = own !== undefined && own.trim() !== '' ? own : english[key];
  const result = found ?? key;
  return vars ? fill(result, vars) : result;
}

export function fill(value: string, vars: Vars): string {
  return value.replace(/\{(\w+)\}/g, (whole, name: string) => (name in vars ? String(vars[name]) : whole));
}

/**
 * Text of a key whose wording changes with a number (Russian, Arabic and others
 * have more than "one" and "other"). The texts are stored as "<key>.<category>"
 * with categories zero, one, two, few, many, other; "<key>.other" always exists in English.
 */
export function textPlural(code: string | null | undefined, key: string, count: number, vars?: Vars): string {
  const category = pluralCategory(code, count);
  const own = code && code !== DEFAULT_LANG ? loaded.get(code) : undefined;
  const pick = (dict: Texts | undefined, cat: string) => {
    const v = dict?.[`${key}.${cat}`];
    return v !== undefined && v.trim() !== '' ? v : undefined;
  };
  const found =
    pick(own, category) ?? pick(own, 'other') ?? pick(english, category) ?? pick(english, 'other') ?? key;
  return fill(found, { count, ...(vars ?? {}) });
}

export function pluralCategory(code: string | null | undefined, count: number): Intl.LDMLPluralRule {
  try {
    return new Intl.PluralRules(languageInfo(code)?.date_locale ?? code ?? DEFAULT_LANG).select(count);
  } catch {
    return 'other';
  }
}

/** Splits a text at "{name}" so the page can put an element (a link, bold text) there. */
export function around(value: string, name: string): [string, string] {
  const at = value.indexOf(`{${name}}`);
  return at === -1 ? [value, ''] : [value.slice(0, at), value.slice(at + name.length + 2)];
}

/** Dates in the language's own format, from the registry's date locale. */
export function formatWithRegistry(
  code: string | null | undefined,
  value: string | null | undefined,
  options: Intl.DateTimeFormatOptions,
): string {
  if (!value) return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  const locale = languageInfo(code)?.date_locale ?? BUILT_IN.date_locale;
  try {
    return new Intl.DateTimeFormat(locale, options).format(d);
  } catch {
    return new Intl.DateTimeFormat(BUILT_IN.date_locale, options).format(d);
  }
}

export function directionOf(code: string | null | undefined): Direction {
  return languageInfo(code)?.direction ?? 'ltr';
}

/** lang and dir on the page, from the registry. */
export function applyDocumentLanguage(code: string) {
  if (typeof document === 'undefined') return;
  document.documentElement.lang = code;
  document.documentElement.dir = directionOf(code);
}

/** Test helpers: put the registry and texts in memory without a network. */
export const testing = {
  reset() {
    languages = [BUILT_IN];
    registryVersion = null;
    registryState = 'idle';
    registryPromise = null;
    loaded.clear();
    requested.clear();
    changed();
  },
  setRegistry(list: LanguageInfo[]) {
    languages = list;
    registryState = 'done';
    registryPromise = Promise.resolve();
    changed();
  },
  setTexts(code: string, area: string, texts: Texts) {
    loaded.set(code, { ...(loaded.get(code) ?? {}), ...texts });
    requested.set(`${code}/${area}`, Promise.resolve(true));
    changed();
  },
};

// ---------------------------------------------------------------------------
// The language of a page
// ---------------------------------------------------------------------------

function readStored(key: string): string | null {
  try {
    return primaryCode(window.localStorage.getItem(key));
  } catch {
    return null;
  }
}

function writeStored(key: string, code: string) {
  try {
    window.localStorage.setItem(key, code);
  } catch {
    // Private browsing or storage off: the pick lasts until the page closes.
  }
}

function browserCodes(): string[] {
  const list = navigator.languages?.length ? navigator.languages : [navigator.language];
  return list.map((tag) => primaryCode(tag)).filter((c): c is string => !!c);
}

/**
 * The language a patient page is shown in.
 *
 * Start value: the language the patient saved on the patient form (``adopt``),
 * else the browser's, else English; a pick on the menu (``choose``) wins over
 * both, is kept in this browser and is never sent to the clinic or written to
 * the patient record. ``lang`` is always a language whose texts are loaded, so
 * a page is never half translated. ``ready`` is true when the first screen can
 * be shown: at once for English, after the texts arrive for another language.
 */
export function usePageLanguage(storageKey: string, areas: readonly string[]) {
  const [explicit, setExplicit] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [browser, setBrowser] = useState<string[]>([]);
  const [mounted, setMounted] = useState(false);
  const [shown, setShown] = useState(DEFAULT_LANG);
  const [settled, setSettled] = useState(false);
  // Counts the picks, so picking the language that just failed to load tries again.
  const [pick, setPick] = useState(0);
  const revisionNow = useI18nRevision();
  const areaKey = areas.join(',');

  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect */
    setExplicit(readStored(storageKey));
    setBrowser(browserCodes());
    setMounted(true);
    /* eslint-enable react-hooks/set-state-in-effect */
    void loadRegistry();
  }, [storageKey]);

  const candidates = [explicit, saved, ...browser];
  const wanted = registryFinished() ? (firstOffered(candidates) ?? DEFAULT_LANG) : null;
  // English as the first candidate needs no network before the first screen.
  const englishFirst = mounted && (candidates.find((c) => !!c) ?? DEFAULT_LANG) === DEFAULT_LANG;

  useEffect(() => {
    if (!mounted) return;
    if (wanted === null) {
      if (englishFirst) setSettled(true); // eslint-disable-line react-hooks/set-state-in-effect
      return;
    }
    if (wanted === DEFAULT_LANG) {
      setShown(DEFAULT_LANG);
      setSettled(true);
      return;
    }
    let alive = true;
    loadTexts(wanted, areaKey.split(',')).then((ok) => {
      if (!alive) return;
      setShown(ok ? wanted : DEFAULT_LANG);
      setSettled(true);
    });
    return () => {
      alive = false;
    };
  }, [mounted, wanted, englishFirst, areaKey, pick]);

  useEffect(() => {
    applyDocumentLanguage(shown);
  }, [shown, revisionNow]);

  const choose = useCallback(
    (code: string) => {
      setExplicit(code);
      writeStored(storageKey, code);
      setPick((n) => n + 1);
      void loadRegistry(); // repeats the request only if it failed before
    },
    [storageKey],
  );

  /** The language code the server sent with the page: the patient's saved language. */
  const adopt = useCallback((code: string | null | undefined) => setSaved(primaryCode(code)), []);

  return {
    lang: shown,
    // A pick the registry does not offer (any more) is not passed on.
    explicit: registryFinished() ? supportedLang(explicit) : explicit,
    saved,
    browser: browser.find((c) => supportedLang(c)) ?? null,
    ready: mounted && settled,
    choose,
    adopt,
  };
}
