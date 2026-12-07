import { formatDate } from './format';
import type { InstrumentId, InstrumentSummary, Schedule } from './types';

/** "every 4 weeks", "every 6 months", "every 10 days" */
export function intervalWords(days: number): string {
  const months = Math.round(days / 30.44);
  if (days >= 59 && Math.abs(days - months * 30.44) <= 2) return `every ${months} months`;
  if (days % 7 === 0) {
    const weeks = days / 7;
    return weeks === 1 ? 'every week' : `every ${weeks} weeks`;
  }
  return `every ${days} days`;
}

/** What the clinic should know about a repeat right now. */
export function scheduleStatus(s: Schedule): string {
  switch (s.state) {
    case 'due':
      return `Due since ${formatDate(s.next_due_at)}`;
    case 'upcoming':
      return `Next due ${formatDate(s.next_due_at)}`;
    case 'waiting':
      return 'Link sent, waiting for the patient';
    case 'retired':
      return 'No longer sent. Stop this repeat; past results stay on record.';
    default:
      return 'Paused: the patient withdrew consent';
  }
}

export const REPEAT_OPTIONS: { weeks: number | null; label: string }[] = [
  { weeks: null, label: 'Just once' },
  { weeks: 2, label: 'Every 2 weeks' },
  { weeks: 4, label: 'Every 4 weeks' },
  { weeks: 26, label: 'Every 6 months' },
];

/** Repeat choices, plus a stored value the standard list does not have (e.g. 3 weeks). */
export function repeatOptionsWith(weeks: number | null | undefined): { weeks: number | null; label: string }[] {
  if (weeks == null || REPEAT_OPTIONS.some((o) => o.weeks === weeks)) return REPEAT_OPTIONS;
  const words = intervalWords(weeks * 7);
  return [...REPEAT_OPTIONS, { weeks, label: words.charAt(0).toUpperCase() + words.slice(1) }].sort(
    (a, b) => (a.weeks ?? 0) - (b.weeks ?? 0),
  );
}

export interface ClinicDefault {
  /** Weeks to prefill, null = just once. */
  weeks: number | null;
  /** The ticked screeners have different clinic defaults, so nothing is prefilled. */
  mixed: boolean;
  /** One line for the form, or null when no clinic default applies. */
  hint: string | null;
}

function words(weeks: number | null): string {
  return weeks == null ? 'just once' : intervalWords(weeks * 7);
}

/**
 * What the Repeat field starts at for the ticked screeners (SRS 4.3.2).
 * One link has one repeat, so a default is used only when every ticked
 * screener shares it. Sending with a repeat replaces a running repeat's
 * interval, so a screener that already repeats for this patient (`running`,
 * instrument id -> interval in days) never gets the clinic default: the form
 * starts at Just once, which leaves that repeat as it is.
 */
export function clinicDefaultRepeat(
  selected: InstrumentId[],
  instruments: InstrumentSummary[],
  running: Partial<Record<InstrumentId, number>> = {},
): ClinicDefault {
  const picked = selected
    .map((id) => instruments.find((i) => i.id === id))
    .filter((i): i is InstrumentSummary => Boolean(i));
  const repeating = picked.filter((i) => running[i.id] != null);
  if (repeating.length > 0) {
    const parts = repeating.map((i) => `${i.short_name} ${intervalWords(running[i.id]!)}`).join(', ');
    const one = repeating.length === 1;
    return {
      weeks: null,
      mixed: false,
      hint: `Already repeating for this patient: ${parts}. Just once keeps ${one ? 'that repeat' : 'those repeats'} as ${one ? 'it is' : 'they are'}.`,
    };
  }
  if (picked.length === 0 || picked.every((i) => i.default_repeat_weeks == null)) {
    return { weeks: null, mixed: false, hint: null };
  }
  const values = new Set(picked.map((i) => i.default_repeat_weeks ?? null));
  if (values.size === 1) {
    const weeks = picked[0].default_repeat_weeks ?? null;
    const names = picked.map((i) => i.short_name).join(' and ');
    return { weeks, mixed: false, hint: `Clinic default for ${names}: ${words(weeks)}.` };
  }
  const parts = picked.map((i) => `${i.short_name} ${words(i.default_repeat_weeks ?? null)}`).join(', ');
  return { weeks: null, mixed: true, hint: `Clinic defaults differ (${parts}). Choose one for this link.` };
}

// --- repeat from a picked date (6 Dec 2026) ----------------------------------
// Plain calendar days as "YYYY-MM-DD". The server checks the same limits on
// the clinic's (Indian) date.

const istDay = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' });
const monthName = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', month: 'short', year: 'numeric' });

export function todayIso(now: Date = new Date()): string {
  return istDay.format(now);
}

function toUtc(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

export function addDays(iso: string, days: number): string {
  const d = toUtc(iso);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** Same day of the month, or the last day when that month is shorter. */
export function addMonths(iso: string, months: number): string {
  const d = toUtc(iso);
  const lastDay = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + months + 1, 0)).getUTCDate();
  return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + months, Math.min(d.getUTCDate(), lastDay)))
    .toISOString()
    .slice(0, 10);
}

/** The next 12 months, each on today's day of the month. */
export function monthChoices(today: string): { value: string; label: string }[] {
  return Array.from({ length: 12 }, (_, i) => {
    const value = addMonths(today, i + 1);
    return { value, label: monthName.format(toUtc(value)) };
  });
}

/** What is wrong with a picked date, in words for the form. Null = fine. */
export function repeatDateProblem(iso: string, today: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return 'Please choose a date.';
  if (iso <= today) return 'Please choose a date after today.';
  if (iso > addMonths(today, 12)) return 'Please choose a date within the next 12 months.';
  return null;
}

/** The gap a picked date repeats at afterwards (same limits as the server: 1 to 52 weeks). */
export function gapDays(iso: string, today: string): number {
  const days = Math.round((toUtc(iso).getTime() - toUtc(today).getTime()) / 86_400_000);
  return Math.min(Math.max(days, 7), 364);
}
