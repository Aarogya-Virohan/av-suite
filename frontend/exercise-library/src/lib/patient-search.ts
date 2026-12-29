/**
 * Patient search rules for the picker (EL-D-028).
 *
 * clinicCode, padPatientNumber, formatPatientNumber and normalizePatientSearch
 * are a copy of the CRM's frontend/crm/src/lib/patientNumber.ts. Change the
 * original there first and keep the two alike.
 */
import type { Patient } from "@/types/exercise";

const WORD = /[A-Za-z][A-Za-z0-9]*/g;

export function clinicCode(clinicName: string | null | undefined): string {
  const words = (clinicName ?? '').match(WORD) ?? [];
  if (words.length === 0) return 'PT';
  if (words.length === 1) return words[0].slice(0, 3).toUpperCase();
  return words
    .slice(0, 3)
    .map((w) => w[0])
    .join('')
    .toUpperCase();
}

export function padPatientNumber(displayNumber: number | null | undefined): string {
  if (displayNumber == null || !Number.isFinite(displayNumber) || displayNumber < 0) return '';
  return String(Math.trunc(displayNumber)).padStart(6, '0');
}

export function formatPatientNumber(
  displayNumber: number | null | undefined,
  clinicName: string | null | undefined,
  storedCode?: string | null,
): string {
  const padded = padPatientNumber(displayNumber);
  const code = storedCode?.trim() || clinicCode(clinicName);
  return padded ? `${code}-${padded}` : '';
}

/**
 * A search term typed as a case ID ("SPC-000123", "ASC2-000004", "#123",
 * "spc 123", "asc2 4") becomes the digits the API matches on. Anything else
 * (names, phones, emails) is returned unchanged.
 *
 * Clinic codes are 1 to 6 capital letters or digits (CLINIC_CODE_PATTERN):
 * - a code of letters only keeps the old rule: separator optional up to 4
 *   letters ("spc12"), 5 or 6 letters need one;
 * - a code with a digit in it needs a separator (- # or space) and at least
 *   one letter, so a phone number typed with a space ("98765 43210") is never
 *   read as a case ID;
 * - plain digits without "#" stay as typed (phone search).
 */
const CASE_ID_LETTERS = /^\s*#?\s*([A-Za-z]{1,6})(\s*[-#]\s*|\s+|)(\d{1,19})\s*$/;
const CASE_ID_ALNUM = /^\s*#?\s*([A-Za-z0-9]{1,6})\s*[-#\s]\s*(\d{1,19})\s*$/;
const HASH_NUMBER = /^\s*#\s*(\d{1,19})\s*$/;

export function normalizePatientSearch(term: string): string {
  const hash = HASH_NUMBER.exec(term);
  if (hash) return hash[1];

  const letters = CASE_ID_LETTERS.exec(term);
  if (letters && (letters[1].length <= 4 || letters[2] !== '')) {
    return letters[3];
  }

  const alnum = CASE_ID_ALNUM.exec(term);
  if (alnum && /[A-Za-z]/.test(alnum[1])) return alnum[2];

  return term;
}

// --------------------------------------------------------------- the picker

/** What the server is asked for: spaces tidied, a Patient ID turned into its digits. */
export function searchTerm(text: string): string {
  return normalizePatientSearch(text.trim().replace(/\s+/g, " "));
}

/** 3 to 6 digits and nothing else: the server matches phone numbers from 7 digits on. */
export function isShortNumber(text: string): boolean {
  return /^\+?[\d\s()-]+$/.test(text.trim()) && /^\d{3,6}$/.test(text.replace(/\D/g, ""));
}

export function patientName(p: Patient): string {
  return [p.first_name, p.last_name].filter(Boolean).join(" ");
}

export interface PatientPage {
  patients: Patient[];
  total: number;
}

export interface SearchState extends PatientPage {
  /** The term the latest request is for. While loading, the rows are older. */
  term: string;
  status: "loading" | "ok" | "error" | "denied";
}

export const INITIAL_SEARCH: SearchState = { term: "", status: "loading", patients: [], total: 0 };

/** Fresh: the rows are the successful answer to exactly the text in the box. */
export function isFresh(state: SearchState, text: string): boolean {
  return state.status === "ok" && state.term === searchTerm(text);
}

/**
 * Debounced server search. A new term cancels the request before it, and only
 * the answer to the newest request is ever reported.
 */
export function createPatientSearcher(
  search: (term: string, signal: AbortSignal) => Promise<PatientPage>,
  onState: (state: SearchState) => void,
  delay = 250
) {
  let state = INITIAL_SEARCH;
  let latest = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let controller: AbortController | undefined;
  const emit = (next: SearchState) => {
    state = next;
    onState(next);
  };
  const stop = () => {
    latest++;
    clearTimeout(timer);
    controller?.abort();
  };
  const run = (term: string, wait: number) => {
    stop();
    const mine = latest;
    emit({ ...state, term, status: "loading" });
    timer = setTimeout(() => {
      controller = new AbortController();
      search(term, controller.signal).then(
        (page) => {
          if (mine === latest) emit({ term, status: "ok", ...page });
        },
        (err) => {
          if (mine !== latest) return;
          const status = (err as { status?: number } | null)?.status === 403 ? "denied" : "error";
          emit({ term, status, patients: [], total: 0 });
        }
      );
    }, wait);
  };
  let started = false;
  return {
    type(text: string) {
      const term = searchTerm(text);
      if (started && term === state.term) return;
      // The list just opened: no typing to wait for.
      run(term, started ? delay : 0);
      started = true;
    },
    retry: () => run(state.term, 0),
    stop,
  };
}

export type KeyAction =
  | { type: "mark"; id: string }
  | { type: "choose"; patient: Patient }
  | { type: "leave" }
  | { type: "none" };

/**
 * What a key in the search box does. "mark" and Enter never act on old rows.
 * Enter chooses the row marked with the arrows, or the only match of typed
 * text. The mark is a patient id, so it stays on the patient if rows move.
 */
export function keyAction(key: string, state: SearchState, text: string, markedId: string | null): KeyAction {
  const rows = state.patients;
  const marked = rows.findIndex((p) => p.id === markedId);
  if (key === "Tab") return state.status === "error" ? { type: "none" } : { type: "leave" };
  if (!isFresh(state, text)) return { type: "none" };
  if ((key === "ArrowDown" || key === "ArrowUp") && rows.length > 0) {
    const step = key === "ArrowDown" ? 1 : -1;
    const next = marked < 0 ? 0 : Math.min(rows.length - 1, Math.max(0, marked + step));
    return { type: "mark", id: rows[next].id };
  }
  if (key === "Enter") {
    const patient = marked >= 0 ? rows[marked] : searchTerm(text) && state.total === 1 ? rows[0] : undefined;
    if (patient) return { type: "choose", patient };
  }
  return { type: "none" };
}
