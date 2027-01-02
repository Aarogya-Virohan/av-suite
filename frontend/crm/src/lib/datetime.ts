/**
 * Date/time helpers for form inputs. "Local" is the clinic's time: India
 * (IST, no daylight saving), whatever zone the device is set to. A device in
 * New York used to book 20:30 for a visit typed as 10:00 (BT-B10).
 *
 * `new Date().toISOString()` is UTC. Using it to prefill <input type="date">
 * or <input type="datetime-local"> shows a time 5h30m behind for IST users
 * (and yesterday's date before 5:30 am). Sending a datetime-local value
 * without a time zone made the backend store it as UTC, so a 10:00 am
 * appointment was saved and shown as 3:30 pm. Always use these helpers.
 */

const pad = (n: number) => String(n).padStart(2, '0');

const INDIA_OFFSET_MS = 330 * 60_000;

/** A moment shifted so that its UTC fields read as the India wall clock. */
const inIndia = (moment: Date) => new Date(moment.getTime() + INDIA_OFFSET_MS);

const isDeviceMidnight = (date: Date) =>
  date.getHours() === 0 && date.getMinutes() === 0 && date.getSeconds() === 0 && date.getMilliseconds() === 0;

/**
 * Today in India as YYYY-MM-DD, or the India day of the given moment.
 *
 * A Date that is exactly midnight on the device is a picked calendar day,
 * built as `new Date(year, month, day)` (HeaderCalendar, month rows of the
 * lead report). It keeps that day: read as a moment it would be the day before
 * on a device east of India. In India both readings are the same.
 */
export function localToday(date?: Date): string {
  if (date && isDeviceMidnight(date)) {
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }
  return clinicToday(date);
}

/**
 * Today as YYYY-MM-DD in India (IST, no daylight saving), whatever zone the
 * device is set to. The server checks a date of birth against this date.
 */
export function clinicToday(now: Date = new Date()): string {
  return inIndia(now).toISOString().slice(0, 10);
}

/** A Date (or ISO string) as YYYY-MM-DDTHH:mm in India time, for datetime-local inputs. */
export function toLocalDateTimeInput(value: Date | string = new Date()): string {
  const date = typeof value === 'string' ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return '';
  return inIndia(date).toISOString().slice(0, 16);
}

const WALL_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/;

/**
 * A datetime-local value (India wall time, no zone) as a UTC ISO string for the API.
 * Returns the input unchanged if it cannot be parsed, so validation can report it.
 */
export function localDateTimeInputToISO(value: string): string {
  const date = new Date(WALL_TIME.test(value) ? `${value}+05:30` : value);
  return Number.isNaN(date.getTime()) ? value : date.toISOString();
}

/** The India clock time of a moment, "06:00 PM". */
export function clinicTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const wall = inIndia(date);
  const hours = wall.getUTCHours();
  return `${pad(hours % 12 || 12)}:${pad(wall.getUTCMinutes())} ${hours < 12 ? 'AM' : 'PM'}`;
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** A calendar day moved by whole days, "2027-03-01" and -1 to "2027-02-28". */
export function shiftDay(day: string, days: number): string {
  const moved = new Date(`${day}T00:00:00Z`);
  moved.setUTCDate(moved.getUTCDate() + days);
  return moved.toISOString().slice(0, 10);
}

/**
 * An India day (YYYY-MM-DD) as two UTC moments for the API: 00:00 and the very
 * end of 23:59, to the microsecond the database keeps. Null when there is no such day.
 */
export function clinicDayRange(day: string): { start: string; end: string } | null {
  const start = new Date(`${day}T00:00:00+05:30`);
  if (!DAY.test(day) || Number.isNaN(start.getTime()) || clinicToday(start) !== day) return null;
  const end = new Date(start.getTime() + 86_400_000 - 1000);
  return { start: start.toISOString(), end: end.toISOString().replace('.000Z', '.999999Z') };
}
