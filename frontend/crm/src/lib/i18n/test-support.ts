/* Test helper: puts the registry and Hindi's booking texts, read from the backend files, in memory. Not used by the app. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { testing, type LanguageInfo } from './runtime';

const ROOT = resolve(__dirname, '../../../../../backend/app/i18n');

export const registryFile = JSON.parse(readFileSync(resolve(ROOT, 'registry.json'), 'utf8')) as {
  areas: string[];
  languages: LanguageInfo[];
};

export function localeFile(code: string, area: string): Record<string, string> {
  return JSON.parse(readFileSync(resolve(ROOT, 'locales', code, `${area}.json`), 'utf8'));
}

export function installHindi(extra: LanguageInfo[] = []) {
  testing.reset();
  testing.setRegistry([...registryFile.languages.filter((l) => l.code === 'en' || l.code === 'hi'), ...extra]);
  testing.setTexts('hi', 'booking', localeFile('hi', 'booking'));
}

installHindi();
