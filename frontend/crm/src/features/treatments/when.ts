/** Dates and times of the patient page as staff read them: India time, "30 Dec 2026", "06:00 PM". */
const ZONE = 'Asia/Kolkata';
const day = new Intl.DateTimeFormat('en-IN', { timeZone: ZONE, day: 'numeric', month: 'short', year: 'numeric' });
const time = new Intl.DateTimeFormat('en-US', { timeZone: ZONE, hour: '2-digit', minute: '2-digit', hour12: true });
const plainDay = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });

const read = (value: string | null | undefined): Date | null => {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date : null;
};

export function dayText(value: string | null | undefined): string {
  const date = read(value);
  return date ? day.format(date) : '';
}

export function timeText(value: string | null | undefined): string {
  const date = read(value);
  // Some engines put a narrow space before AM / PM.
  return date ? time.format(date).replace(/\s/g, ' ') : '';
}

export function dayTimeText(value: string | null | undefined): string {
  const date = read(value);
  return date ? `${dayText(value)}, ${timeText(value)}` : '';
}

/** A date of birth has no time and no zone: "2021-05-21" is 21 May 2021 everywhere. */
export function birthDateText(value: string | null | undefined): string {
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value ?? '') ? read(`${value}T00:00:00Z`) : null;
  return date ? plainDay.format(date) : (value ?? '');
}

/** The India day as YYYY-MM-DD, for links and for grouping. */
export function dayKey(value: string | null | undefined): string {
  const date = read(value);
  return date ? new Date(date.getTime() + 330 * 60_000).toISOString().slice(0, 10) : '';
}
