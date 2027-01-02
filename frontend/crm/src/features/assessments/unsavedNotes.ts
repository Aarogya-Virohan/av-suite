/*
 * Note text that is typed and not saved yet, kept while the person moves
 * through the CRM (LIVE-B2). Only in memory: health data never goes into
 * browser storage. A save, a discard or another person signing in clears it.
 */
import { create } from 'zustand';
import { useAuthStore } from '../../store';

export type NoteText = {
  diagnosis: string;
  area: string | null;
  pain_vas: number | null;
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
  is_reassessment: boolean;
};

export interface UnsavedNote {
  text: NoteText;
  /** updated_at of the stored note this text started from; undefined for a new note. */
  startedFrom?: string;
  /** The server refused it: the stored note is newer. */
  changedElsewhere?: boolean;
  typedAt: number;
}

interface UnsavedState {
  notes: Record<string, UnsavedNote>;
  saving: Record<string, 'draft' | 'final'>;
  /** Id a new note got when it was saved, until the page has opened it. */
  created: Record<string, string>;
}

const EMPTY: UnsavedState = { notes: {}, saving: {}, created: {} };

export const useUnsavedNotes = create<UnsavedState>(() => EMPTY);

const without = <T,>(all: Record<string, T>, key: string): Record<string, T> => {
  const rest = { ...all };
  delete rest[key];
  return rest;
};

export const patientPrefix = (clinicId: string | null, userId: string | null, patientId: string) => `${clinicId}|${userId}|${patientId}|`;

export function keepUnsaved(key: string, note: Omit<UnsavedNote, 'typedAt'>) {
  useUnsavedNotes.setState((s) => ({ notes: { ...s.notes, [key]: { ...note, typedAt: Date.now() } } }));
}

export function dropUnsaved(key: string) {
  useUnsavedNotes.setState((s) => (s.notes[key] ? { notes: without(s.notes, key) } : s));
}

/** False when this note is being saved already: a double click saves once. */
export function startSaving(key: string, kind: 'draft' | 'final'): boolean {
  if (useUnsavedNotes.getState().saving[key]) return false;
  useUnsavedNotes.setState((s) => ({ saving: { ...s.saving, [key]: kind } }));
  return true;
}

export function endSaving(key: string) {
  useUnsavedNotes.setState((s) => ({ saving: without(s.saving, key) }));
}

export function noteCreated(key: string, id: string) {
  useUnsavedNotes.setState((s) => ({ created: { ...s.created, [key]: id } }));
}

export function takeCreated(key: string) {
  useUnsavedNotes.setState((s) => (s.created[key] ? { created: without(s.created, key) } : s));
}

/** Key of the text typed last for this patient, if any. */
export function latestUnsaved(prefix: string): string | null {
  const mine = Object.entries(useUnsavedNotes.getState().notes).filter(([key]) => key.startsWith(prefix));
  mine.sort((a, b) => b[1].typedAt - a[1].typedAt);
  return mine[0]?.[0] ?? null;
}

// The browser's own question before the window is closed or loaded again, on
// every page of the CRM and only while there is unsaved text.
const askBeforeLeaving = (event: BeforeUnloadEvent) => {
  event.preventDefault();
  event.returnValue = '';
};
if (typeof window !== 'undefined') {
  useUnsavedNotes.subscribe((state) => {
    if (Object.keys(state.notes).length) window.addEventListener('beforeunload', askBeforeLeaving);
    else window.removeEventListener('beforeunload', askBeforeLeaving);
  });
}

// An ended session keeps the text for the same person; anybody else starts empty.
let lastUser = useAuthStore.getState().userId;
useAuthStore.subscribe(({ userId }) => {
  if (!userId) return;
  if (lastUser && lastUser !== userId) useUnsavedNotes.setState(EMPTY);
  lastUser = userId;
});
