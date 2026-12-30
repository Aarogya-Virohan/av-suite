'use client';

import React, { useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { Activity, Baby, FileCheck, Heart, Loader2, Lock, Plus, Save, Stethoscope, Zap } from 'lucide-react';
import { useAssessments, useCreateAssessment, useUpdateAssessment, type SoapNote } from '../../assessments/api';
import { AskBefore } from '../../assessments/AskBefore';
import {
  dropUnsaved,
  endSaving,
  keepUnsaved,
  latestUnsaved,
  noteCreated,
  patientPrefix,
  startSaving,
  takeCreated,
  useUnsavedNotes,
  type NoteText,
} from '../../assessments/unsavedNotes';
import { LoadError } from '../../treatments/LoadError';
import { dayTimeText } from '../../treatments/when';
import { apiErrorCode } from '../../../lib/api-client';
import { useAuthStore } from '../../../store';
import { canPerformAction, usePermissionSubscription } from '../../../config/permissions';
import { Badge, Button, Card, FieldLabel, inputClass } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';

/*
 * Rewritten after verifying against the API (Decisions.md D-019):
 * - "Draft (Autosaving)" / "autosaved every 2 seconds" was shown but the
 *   autosave function was empty: nothing was saved until Finalize. There is now
 *   a real "Save draft", an "unsaved changes" marker and a leave-page warning.
 * - The pain VAS (default 6) was never sent. It now starts unset and is saved
 *   in form_data.pain_vas.
 * - Chip labels did not match the stored values (Neuro saved "chiropractic",
 *   Cardio "osteopathy", ...). The backend enum lists ortho/neuro/... but the
 *   database enum does not contain them (500 on save, L-25), so the area is
 *   stored in form_data.area and specialty stays "physiotherapy".
 * - "Finalized" was read from finalized_at, which the API never returns, so a
 *   finalized note still looked like a draft. It now uses `finalized`.
 * - "Re-open (Admin Only)" always failed: the backend never edits finalized
 *   notes. Removed; corrections go in a new note.
 * - Only the first note was ever shown; there is now a note list and "New note".
 *
 * Typed text lives in features/assessments/unsavedNotes.ts until it is saved,
 * so it survives a change of tab, note or page (LIVE-B2). Only the author
 * changes a draft; the server decides, this page only shows it (LIVE-B8).
 */

const AREAS = [
  { key: 'ortho', label: 'Ortho', icon: Activity },
  { key: 'neuro', label: 'Neuro', icon: Stethoscope },
  { key: 'cardiopulm', label: 'Cardio-pulmonary', icon: Heart },
  { key: 'sports', label: 'Sports', icon: Zap },
  { key: 'paeds', label: 'Paediatrics', icon: Baby },
  { key: 'general', label: 'General', icon: FileCheck },
] as const;

const SOAP_FIELDS = [
  { key: 'subjective', label: 'Subjective (S)', placeholder: 'Patient reported symptoms, pain history, and limitations...' },
  { key: 'objective', label: 'Objective (O)', placeholder: 'Physical findings, ROM tests, posture analysis...' },
  { key: 'assessment', label: 'Assessment (A)', placeholder: 'Clinical impression and progress comparison...' },
  { key: 'plan', label: 'Plan (P)', placeholder: 'Treatment goals, frequency of visits, home routine...' },
] as const;

const emptyText = (isReassessment = false): NoteText => ({
  diagnosis: '',
  area: null,
  pain_vas: null,
  subjective: '',
  objective: '',
  assessment: '',
  plan: '',
  is_reassessment: isReassessment,
});

function textOf(note: SoapNote): NoteText {
  const f = (note.form_data || {}) as Record<string, any>;
  return {
    diagnosis: note.diagnosis || '',
    area: typeof f.area === 'string' ? f.area : null,
    pain_vas: typeof f.pain_vas === 'number' ? f.pain_vas : null,
    subjective: String(f.subjective || ''),
    objective: String(f.objective || ''),
    assessment: String(f.assessment || ''),
    plan: String(f.plan || ''),
    is_reassessment: !!note.is_reassessment,
  };
}

const FORM_KEYS = ['subjective', 'objective', 'assessment', 'plan', 'area', 'pain_vas'] as const;
const formOf = (text: NoteText) => Object.fromEntries(FORM_KEYS.map((k) => [k, text[k]]));

/** Only what the person changed. Keys of the stored note this page does not know stay in it. */
function changesOf(note: SoapNote, text: NoteText): Record<string, unknown> {
  const before = textOf(note);
  const changes: Record<string, unknown> = {};
  if (text.diagnosis !== before.diagnosis) changes.diagnosis = text.diagnosis.trim() || null;
  if (text.is_reassessment !== before.is_reassessment) changes.is_reassessment = text.is_reassessment;
  if (FORM_KEYS.some((k) => text[k] !== before[k])) changes.form_data = { ...(note.form_data ?? {}), ...formOf(text) };
  return changes;
}

/** The whole text for the clipboard, to take it over into the newer version. */
function plainText(text: NoteText): string {
  return [
    ['Diagnosis', text.diagnosis],
    ['Pain VAS', text.pain_vas === null ? '' : `${text.pain_vas}/10`],
    ...SOAP_FIELDS.map((f) => [f.label, text[f.key]]),
  ]
    .filter(([, value]) => value.trim())
    .map(([label, value]) => `${label}: ${value}`)
    .join('\n');
}

function writtenBy(note: SoapNote): string {
  if (note.author_name === undefined) return ''; // a server from before this change
  const author = note.author_name ? `Written by ${note.author_name}` : 'Author not recorded';
  return note.finished_by_name ? `${author}, finished by ${note.finished_by_name}` : author;
}

function painTone(v: number) {
  if (v <= 3) return 'border-ok bg-ok text-white';
  if (v <= 6) return 'border-warn bg-warn text-white';
  return 'border-danger bg-danger text-white';
}

type NoteFilter = 'all' | 'initial' | 'reassessment';

const FILTERS: { key: NoteFilter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'initial', label: 'Initial' },
  { key: 'reassessment', label: 'Re-assessment' },
];

const typeLabel = (isReassessment: boolean) => (isReassessment ? 'Re-assessment' : 'Initial');

/*
 * SOAP notes and re-assessments are rows of the same table (soap_assessments,
 * flag is_reassessment). They used to be two tabs rendering this component
 * twice with a filter, which looked like duplicated data (founder feedback
 * C-06). One tab now shows both, with a filter and a type badge per note.
 */
export function SoapNotesTab({ patientId, openNoteId }: { patientId: string; openNoteId?: string | null }) {
  usePermissionSubscription();
  const canCreate = canPerformAction('createAssessment');
  const canEdit = canPerformAction('editAssessment');
  const isAdmin = useAuthStore((s) => s.role) === 'admin';
  // A session that ends clears the store; the text on the screen still belongs to the same person.
  const signedIn = useAuthStore((s) => s.userId);
  const clinicId = useAuthStore((s) => s.clinicId);
  const owner = useRef({ userId: signedIn, clinicId });
  if (signedIn) owner.current = { userId: signedIn, clinicId };
  const { userId } = owner.current;
  const prefix = patientPrefix(owner.current.clinicId, userId, patientId);

  const [filter, setFilter] = useState<NoteFilter>('all');
  const { data: assessmentsResponse, isLoading, isError, isFetching, refetch } = useAssessments(patientId);
  const createAssessment = useCreateAssessment();
  const updateAssessment = useUpdateAssessment();

  const allNotes = useMemo(
    () => [...(assessmentsResponse?.data ?? [])].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))),
    [assessmentsResponse?.data],
  );
  const notes = allNotes.filter((a) => filter === 'all' || !!a.is_reassessment === (filter === 'reassessment'));

  const [selectedId, setSelectedId] = useState<string | 'new' | null>(null);
  const [restored, setRestored] = useState<string | null>(null);
  const [asking, setAsking] = useState<'discard' | 'reload' | null>(null);
  const editorRef = useRef<HTMLDivElement>(null);
  const unsavedNotes = useUnsavedNotes((s) => s.notes);
  const savingNotes = useUnsavedNotes((s) => s.saving);
  const createdId = useUnsavedNotes((s) => s.created[`${prefix}new`]);

  const open = (id: string | 'new') => {
    setSelectedId(id);
    setRestored(useUnsavedNotes.getState().notes[prefix + id] ? id : null);
    setAsking(null);
  };

  // First the note that was asked for, then text that is not saved yet, then
  // the latest note, or a new note if there are none.
  React.useEffect(() => {
    if (selectedId !== null || !assessmentsResponse) return;
    const asked = openNoteId && allNotes.some((n) => n.id === openNoteId) ? openNoteId : null;
    const unsavedId = latestUnsaved(prefix)?.slice(prefix.length);
    const known = unsavedId === 'new' || allNotes.some((n) => n.id === unsavedId) ? unsavedId : null;
    open(asked ?? known ?? allNotes[0]?.id ?? 'new');
    // On a phone the note is below the list.
    if (asked) editorRef.current?.scrollIntoView?.({ block: 'start' });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [assessmentsResponse, selectedId]);

  // A new note that was saved (also while another tab was open) is now that note.
  React.useEffect(() => {
    if (!createdId) return;
    takeCreated(`${prefix}new`);
    setSelectedId((current) => (current === 'new' ? createdId : current));
  }, [createdId, prefix]);

  const noteId = selectedId ?? 'new';
  const key = prefix + noteId;
  const note = noteId === 'new' ? null : (allNotes.find((n) => n.id === noteId) ?? null);
  const unsaved = unsavedNotes[key];
  const saving = savingNotes[key];
  const hasAnyNote = allNotes.length > 0;
  // A patient's first note is the initial assessment; later ones default to re-assessment.
  const draft = unsaved?.text ?? (note ? textOf(note) : emptyText(hasAnyNote || filter === 'reassessment'));
  const dirty = !!unsaved;
  const busy = !!saving;

  const isFinalized = !!note?.finalized;
  const isAuthor = !note || note.therapist_id === userId;
  const finishesForAuthor = !!note && !isAuthor && isAdmin && note.author_works_here === false;
  // #8: a new note needs assessments.create, changing a saved one needs assessments.edit.
  const mayWrite = note ? canEdit && !isFinalized && (isAuthor || finishesForAuthor) : canCreate;
  const locked = !mayWrite || saving === 'final';
  const changedElsewhere = !busy && !!unsaved && !!note && (!!unsaved.changedElsewhere || unsaved.startedFrom !== note.updated_at);
  const title = draft.is_reassessment ? 'Re-assessment' : 'Initial SOAP note';

  const edit = <K extends keyof NoteText>(field: K, value: NoteText[K]) => {
    if (locked) return;
    // Read from the store: two changes in one step must not lose the first.
    const now = useUnsavedNotes.getState().notes[key];
    keepUnsaved(key, {
      text: { ...(now?.text ?? draft), [field]: value },
      startedFrom: now ? now.startedFrom : note?.updated_at,
      changedElsewhere: now?.changedElsewhere,
    });
  };

  const hasContent = !!(draft.diagnosis.trim() || draft.subjective.trim() || draft.objective.trim() || draft.assessment.trim() || draft.plan.trim());

  const save = async (finalize: boolean) => {
    if (!hasContent) {
      toast.error('Write something in the note before saving');
      return;
    }
    if (useUnsavedNotes.getState().saving[key]) return;
    if (finalize && !window.confirm('Finalize this note? Finalized notes are locked and cannot be edited. Corrections go in a new note.')) {
      return;
    }
    if (!startSaving(key, finalize ? 'final' : 'draft')) return;
    try {
      const saved: SoapNote = note
        ? await updateAssessment.mutateAsync({
            id: note.id,
            values: {
              ...changesOf(note, draft),
              ...(finalize ? { finalized: true } : {}),
              expected_updated_at: unsaved?.startedFrom ?? note.updated_at,
            },
          })
        : await createAssessment.mutateAsync({
            patient_id: patientId,
            therapist_id: userId || undefined,
            specialty: 'physiotherapy',
            diagnosis: draft.diagnosis.trim() || null,
            is_reassessment: draft.is_reassessment,
            finalized: finalize,
            form_data: formOf(draft),
          });
      // Text typed while the answer was on its way is newer than what was saved.
      const typed = useUnsavedNotes.getState().notes[key]?.text;
      if (typed && typed !== draft && !saved.finalized) keepUnsaved(prefix + saved.id, { text: typed, startedFrom: saved.updated_at });
      else dropUnsaved(key);
      if (!note) {
        dropUnsaved(key);
        noteCreated(key, saved.id);
        setSelectedId((current) => (current === 'new' ? saved.id : current));
      }
      setRestored(null);
      toast.success(finalize ? `${title} finalized and locked` : 'Draft saved');
    } catch (err: any) {
      const now = useUnsavedNotes.getState().notes[key];
      if (now && apiErrorCode(err) === 'CHANGED_ELSEWHERE') keepUnsaved(key, { ...now, changedElsewhere: true });
      toast.error(err?.message || 'Failed to save note');
    } finally {
      endSaving(key);
    }
  };

  const dropText = () => {
    dropUnsaved(key);
    setRestored(null);
    setAsking(null);
    if (asking === 'reload') void refetch();
  };

  const copyText = async () => {
    try {
      await navigator.clipboard.writeText(plainText(draft));
      toast.success('Your text is copied');
    } catch {
      toast.error('Could not copy. Select the text and copy it yourself.');
    }
  };

  const saveButtons = mayWrite && (
    <div className="flex flex-wrap items-center gap-2">
      {!finishesForAuthor && (
        <Button variant="secondary" onClick={() => save(false)} disabled={busy || !dirty || changedElsewhere}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          Save draft
        </Button>
      )}
      <Button onClick={() => save(true)} disabled={busy || changedElsewhere}>
        <FileCheck className="h-4 w-4" />
        Finalize & lock
      </Button>
    </div>
  );

  if (isLoading) {
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted">
        <Loader2 className="h-4 w-4 animate-spin text-grove" /> Loading notes...
      </Card>
    );
  }
  if (isError && !assessmentsResponse) {
    return <LoadError what="notes" onRetry={() => void refetch()} busy={isFetching} />;
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[240px_minmax(0,1fr)]">
      {/* Note history */}
      <Card className="h-fit space-y-2 p-3">
        {canCreate && (
          <Button variant="secondary" className="h-9 w-full" onClick={() => open('new')}>
            <Plus className="h-4 w-4" /> New note
          </Button>
        )}
        {(noteId === 'new' || unsavedNotes[`${prefix}new`]) && (
          <button
            type="button"
            onClick={() => open('new')}
            className="w-full cursor-pointer rounded-lg border border-grove/30 bg-grove-wash px-3 py-2 text-left text-xs font-semibold text-grove"
          >
            New note (not saved yet)
          </button>
        )}
        <div role="group" aria-label="Filter notes" className="flex gap-1 rounded-lg bg-canvas p-1">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              type="button"
              aria-pressed={filter === f.key}
              onClick={() => setFilter(f.key)}
              className={cn(
                'flex-1 cursor-pointer rounded-md px-1.5 py-1 text-[11px] font-semibold transition-colors',
                filter === f.key ? 'bg-card text-ink shadow-sm' : 'text-muted hover:text-ink',
              )}
            >
              {f.label}
            </button>
          ))}
        </div>
        {notes.length === 0 && (
          <p className="px-1 py-2 text-xs text-muted">
            {filter === 'all' ? 'No notes yet.' : `No ${typeLabel(filter === 'reassessment').toLowerCase()} notes yet.`}
          </p>
        )}
        {notes.map((n) => {
          const area = AREAS.find((a) => a.key === (n.form_data as any)?.area)?.label;
          return (
            <button
              key={n.id}
              type="button"
              onClick={() => open(n.id)}
              className={cn(
                'w-full cursor-pointer rounded-lg border px-3 py-2 text-left transition-colors',
                selectedId === n.id ? 'border-grove bg-grove-wash' : 'border-line hover:bg-canvas',
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-ink">{dayTimeText(n.created_at)}</span>
                {n.finalized ? <Lock className="h-3.5 w-3.5 text-ok" aria-label="Finalized" /> : <span className="text-[10px] font-bold uppercase text-warn">Draft</span>}
              </div>
              <span
                className={cn(
                  'mt-1 inline-block rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide',
                  n.is_reassessment ? 'bg-info-wash text-info' : 'bg-grove-wash text-grove',
                )}
              >
                {typeLabel(!!n.is_reassessment)}
              </span>
              {unsavedNotes[prefix + n.id] && <span className="ml-1.5 text-[10px] font-bold uppercase text-warn">Not saved</span>}
              <p className="mt-0.5 truncate text-xs text-muted">{n.diagnosis || area || 'No diagnosis'}</p>
              <p className="mt-0.5 text-xs text-muted [overflow-wrap:anywhere]">{writtenBy(n)}</p>
            </button>
          );
        })}
      </Card>

      {/* Editor */}
      <div ref={editorRef} className="min-w-0 scroll-mt-20 space-y-5">
        {(changedElsewhere || (dirty && restored === noteId)) && (
          <Card role="status" className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm text-ink-2">
            <p className="min-w-0 flex-1">
              {changedElsewhere ? 'Someone else changed this in the meantime. Reload to see the new version.' : 'Unsaved text restored'}
            </p>
            <div className="flex flex-wrap gap-2">
              {changedElsewhere && (
                <Button type="button" variant="ghost" onClick={copyText}>
                  Copy my text
                </Button>
              )}
              <Button type="button" variant="secondary" disabled={busy} onClick={() => setAsking(changedElsewhere ? 'reload' : 'discard')}>
                {changedElsewhere ? 'Reload' : 'Discard'}
              </Button>
            </div>
          </Card>
        )}
        <Card className="flex flex-col items-start justify-between gap-4 p-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-display text-base font-bold text-ink">{title}</h3>
              {isFinalized ? (
                <Badge tone="ok">Finalized</Badge>
              ) : dirty ? (
                <Badge tone="warn">Unsaved changes</Badge>
              ) : note ? (
                <Badge tone="info">Draft saved</Badge>
              ) : (
                <Badge tone="neutral">New</Badge>
              )}
            </div>
            <p className="mt-0.5 text-xs text-muted">
              {isFinalized
                ? 'Finalized notes are locked. Start a new note for corrections or follow-up.'
                : finishesForAuthor && canEdit
                  ? 'The author no longer works here. You can finish this note; it will show both names.'
                  : note && !isAuthor
                    ? 'Only the author can change this draft. You can read it.'
                    : !mayWrite
                      ? 'You can read this note. Ask your admin if you need to change it.'
                      : 'Save a draft any time; finalize when the note is complete.'}
            </p>
            {note && <p className="mt-0.5 text-xs font-semibold text-ink-2 [overflow-wrap:anywhere]">{writtenBy(note)}</p>}
          </div>
          {saveButtons}
        </Card>

        <Card className="space-y-5 p-5">
          {!locked && (
            <div>
              <FieldLabel>Note type</FieldLabel>
              <div role="group" aria-label="Note type" className="flex flex-wrap gap-2">
                {[false, true].map((isRe) => (
                  <button
                    key={String(isRe)}
                    type="button"
                    aria-pressed={draft.is_reassessment === isRe}
                    onClick={() => edit('is_reassessment', isRe)}
                    className={cn(
                      'cursor-pointer rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors',
                      draft.is_reassessment === isRe ? 'border-grove bg-grove text-white' : 'border-line bg-card text-ink-2 hover:border-grove',
                    )}
                  >
                    {typeLabel(isRe)}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div>
            <FieldLabel>Clinical area</FieldLabel>
            <div className="flex flex-wrap items-center gap-2">
              {AREAS.map((a) => {
                const Icon = a.icon;
                const active = draft.area === a.key;
                return (
                  <button
                    key={a.key}
                    type="button"
                    disabled={locked}
                    aria-pressed={active}
                    onClick={() => edit('area', active ? null : a.key)}
                    className={cn(
                      'flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60',
                      active ? 'border-grove bg-grove text-white' : 'border-line bg-card text-ink-2 hover:border-grove',
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {a.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <FieldLabel>Pain VAS (0 to 10)</FieldLabel>
              {draft.pain_vas !== null && !locked && (
                <button type="button" onClick={() => edit('pain_vas', null)} className="cursor-pointer text-xs font-semibold text-muted hover:text-ink">
                  Clear
                </button>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {Array.from({ length: 11 }, (_, i) => (
                <button
                  key={i}
                  type="button"
                  disabled={locked}
                  aria-pressed={draft.pain_vas === i}
                  onClick={() => edit('pain_vas', i)}
                  className={cn(
                    'h-9 w-9 cursor-pointer rounded-lg border text-xs font-bold transition-colors disabled:cursor-not-allowed',
                    draft.pain_vas === i ? painTone(i) : 'border-line bg-card text-ink-2 hover:bg-canvas',
                  )}
                >
                  {i}
                </button>
              ))}
              {draft.pain_vas === null && <span className="ml-1 text-xs text-muted">Not recorded</span>}
            </div>
          </div>

          <div>
            <FieldLabel htmlFor={'soap-dx'}>Clinical Diagnosis</FieldLabel>
            <input
              id={'soap-dx'}
              type="text"
              disabled={locked && !dirty}
              readOnly={locked}
              value={draft.diagnosis}
              onChange={(e) => edit('diagnosis', e.target.value)}
              placeholder="e.g. Lumbar disc herniation L4-L5"
              className={inputClass}
            />
          </div>

          {SOAP_FIELDS.map((f) => (
            <div key={f.key}>
              <label htmlFor={`soap-${f.key}`} className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-grove">
                {f.label}
              </label>
              <textarea
                id={`soap-${f.key}`}
                rows={3}
                disabled={locked && !dirty}
                readOnly={locked}
                value={draft[f.key]}
                onChange={(e) => edit(f.key, e.target.value)}
                placeholder={f.placeholder}
                className={cn(inputClass, 'h-auto py-2')}
              />
            </div>
          ))}
          {saveButtons && (
            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
              {dirty && !changedElsewhere && (
                <Button type="button" variant="ghost" disabled={busy} onClick={() => setAsking('discard')}>
                  Discard changes
                </Button>
              )}
              {saveButtons}
            </div>
          )}
        </Card>
      </div>

      {asking && dirty && (
        <AskBefore
          title={asking === 'reload' ? 'Load the new version?' : 'Discard the unsaved text?'}
          text={
            asking === 'reload'
              ? 'The text you typed in this note will be gone. Copy it first if you still need it.'
              : 'What you typed since the last save will be gone.'
          }
          keep="Keep my text"
          go={asking === 'reload' ? 'Load new version' : 'Discard'}
          onKeep={() => setAsking(null)}
          onGo={dropText}
        />
      )}
    </div>
  );
}
