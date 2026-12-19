'use client';

import { PAGE_AREAS } from './index';
import { usePageLanguage } from './runtime';

/**
 * The patient's language on the public pages (see usePageLanguage). The pick is
 * kept in this browser while the patient moves between the pages and after a
 * reload, and is never written to the patient record.
 */
const STORAGE_KEY = 'av-patient-language';

export function usePatientLanguage() {
  return usePageLanguage(STORAGE_KEY, PAGE_AREAS);
}
