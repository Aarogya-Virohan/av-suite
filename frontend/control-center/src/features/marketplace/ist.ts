import { ISO_DAY } from '@/lib/dates';

/* Dates of links and banners are typed and shown in Indian time (UTC+05:30, no summer time). */
const IST_MS = 330 * 60_000;

export interface IstParts {
  day: string;
  time: string;
}

export function toIst(iso: string | null): IstParts {
  if (!iso) return { day: '', time: '' };
  const local = new Date(new Date(iso).getTime() + IST_MS).toISOString();
  return { day: local.slice(0, 10), time: local.slice(11, 16) };
}

/** Null when there is no day. An empty time takes the fallback. */
export function fromIst({ day, time }: IstParts, fallbackTime: string): string | null {
  if (!ISO_DAY.test(day)) return null;
  return `${day}T${/^\d{2}:\d{2}$/.test(time) ? time : fallbackTime}:00+05:30`;
}
