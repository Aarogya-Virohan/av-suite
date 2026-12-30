import { dayKey } from './when';

export interface PainReading {
  id: string;
  score: number;
  at: string;
  source: 'Treatment session' | 'SOAP note' | 'SOAP note, draft';
}

interface SessionLike {
  id: string;
  treatment_date?: string | null;
  created_at?: string | null;
  pain_score?: number | null;
}
interface NoteLike {
  id: string;
  created_at: string;
  finalized?: boolean;
  form_data?: Record<string, unknown>;
}

const isScore = (v: unknown): v is number => typeof v === 'number' && v >= 0 && v <= 10;

/** Every recorded pain value of a patient, oldest first, from sessions and from SOAP notes. */
export function painReadings(sessions: SessionLike[], notes: NoteLike[]): PainReading[] {
  const all: (PainReading & { savedAt: string })[] = [];
  for (const s of sessions) {
    const at = s.treatment_date || s.created_at;
    if (at && isScore(s.pain_score)) all.push({ id: s.id, score: s.pain_score, at, source: 'Treatment session', savedAt: s.created_at ?? at });
  }
  for (const n of notes) {
    const score = n.form_data?.pain_vas;
    if (isScore(score)) all.push({ id: n.id, score, at: n.created_at, source: n.finalized ? 'SOAP note' : 'SOAP note, draft', savedAt: n.created_at });
  }
  const time = (v: string) => new Date(v).getTime();
  return all.sort((a, b) => time(a.at) - time(b.at) || time(a.savedAt) - time(b.savedAt)).map(({ savedAt: _savedAt, ...reading }) => reading);
}

/** The readings of each India day together, newest day first; nothing is averaged. */
export function painByDay(readings: PainReading[]): { day: string; values: PainReading[] }[] {
  const days = new Map<string, PainReading[]>();
  for (const r of readings) days.set(dayKey(r.at), [...(days.get(dayKey(r.at)) ?? []), r]);
  return [...days].map(([day, values]) => ({ day, values })).reverse();
}
