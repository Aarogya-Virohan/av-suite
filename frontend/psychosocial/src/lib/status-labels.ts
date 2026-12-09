/**
 * The only status words staff read. Every backend value of a questionnaire
 * (session), a link (assignment) and a sent link maps to exactly one of them.
 */
export const STATUS_WORDS = ['Waiting for patient', 'Answering', 'Done', 'Link closed', 'Cancelled'] as const;
export type StatusWord = (typeof STATUS_WORDS)[number];
export type StatusTone = 'neutral' | 'info' | 'ok' | 'warn';

export interface StatusInfo {
  label: StatusWord;
  tone: StatusTone;
}

const WAITING: StatusInfo = { label: 'Waiting for patient', tone: 'neutral' };
const ANSWERING: StatusInfo = { label: 'Answering', tone: 'info' };
const DONE: StatusInfo = { label: 'Done', tone: 'ok' };
const CLOSED: StatusInfo = { label: 'Link closed', tone: 'warn' };
const CANCELLED: StatusInfo = { label: 'Cancelled', tone: 'neutral' };

const MAP = {
  session: { pending: WAITING, in_progress: ANSWERING, completed: DONE, cancelled: CANCELLED },
  assignment: { active: WAITING, expired: CLOSED, completed: DONE, cancelled: CANCELLED },
  sentLink: { pending: WAITING, expired: CLOSED, completed: DONE, cancelled: CANCELLED },
} as const;

export type StatusKind = keyof typeof MAP;

export function statusInfo(kind: StatusKind, value: string): StatusInfo {
  return (MAP[kind] as Record<string, StatusInfo>)[value] ?? CLOSED;
}
