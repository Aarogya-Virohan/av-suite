'use client';

import React from 'react';
import { Activity, ClipboardList, Loader2, Minus, Printer, TrendingDown, TrendingUp } from 'lucide-react';
import { useTreatments } from '../../treatments/api';
import { useAssessments, type SoapNote } from '../../assessments/api';
import { LoadError } from '../../treatments/LoadError';
import { dayText } from '../../treatments/when';
import { painByDay, painReadings, type PainReading } from '../../treatments/pain';
import { hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { Badge, Button, Card, KpiCard } from '../../../components/ui/brand';

/*
 * Fixes:
 * - "Export Progression PDF" called /documents/{patientId}/download, i.e. the
 *   patient id as a document id: always 404 (verified), and it never saved a
 *   file even on success. There is no progression PDF endpoint, so the tab now
 *   prints itself (browser "Save as PDF") from the data shown.
 * - A worse pain score showed as "Pain Reduction ▼ -3 pts". The change is now
 *   labelled improved / worse / no change.
 * - Baseline and latest re-assessment assumed the API order and picked any
 *   note. Notes are sorted by date; baseline is the first SOAP assessment and
 *   "latest" is the most recent re-assessment.
 * - Sessions are sorted by date before taking initial/current pain (the API
 *   does not order them, Decisions.md D-012).
 * - Pain comes from sessions and from SOAP notes, each with its source (LIVE-B9).
 */

/** Under a pain number: when it was recorded and where. */
function From({ reading }: { reading: PainReading | null }) {
  if (!reading) return null;
  return (
    <span className="text-muted">
      {dayText(reading.at)} · {reading.source}
    </span>
  );
}

function NoteSummary({ note, empty }: { note: SoapNote | null; empty: string }) {
  if (!note) return <p className="text-sm italic text-muted">{empty}</p>;
  const f = (note.form_data || {}) as Record<string, any>;
  const rows: [string, string][] = [
    ['Diagnosis', note.diagnosis || ''],
    ['Pain VAS', typeof f.pain_vas === 'number' ? `${f.pain_vas}/10` : ''],
    ['Subjective', f.subjective || ''],
    ['Objective', f.objective || ''],
    ['Assessment', f.assessment || ''],
  ];
  return (
    <div className="space-y-1.5 text-sm">
      <p className="text-xs text-muted">
        {dayText(note.created_at)} · {note.finalized ? 'Finalized' : 'Draft'}
        {note.author_name && ` · Written by ${note.author_name}`}
        {note.finished_by_name && `, finished by ${note.finished_by_name}`}
      </p>
      {rows.map(([label, value]) => (
        <p key={label} className="text-ink-2">
          <span className="font-semibold text-ink">{label}: </span>
          {value || <span className="italic text-slate-400">Not recorded</span>}
        </p>
      ))}
    </div>
  );
}

export function ProgressionTab({ patientId, patientName }: { patientId: string; patientName?: string }) {
  usePermissionSubscription();
  // Not asked for without access: the server refuses it.
  const seesNotes = hasCapability('assessments.view');
  const treatmentsQuery = useTreatments(patientId);
  const notesQuery = useAssessments(seesNotes ? patientId : '');
  const sessions = treatmentsQuery.data?.data ?? [];
  const assessments = [...(notesQuery.data?.data ?? [])].sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));

  const readings = painReadings(sessions, assessments);
  const first = readings[0] ?? null;
  const last = readings[readings.length - 1] ?? null;
  const initialPain = first?.score ?? null;
  const currentPain = last?.score ?? null;
  const delta = first && last && readings.length > 1 ? first.score - last.score : null;

  const baseline = assessments.find((a) => !a.is_reassessment) ?? null;
  const latestReassessment = [...assessments].reverse().find((a) => a.is_reassessment) ?? null;

  const changeLabel =
    delta === null ? 'Not enough data' : delta > 0 ? `Improved by ${delta}` : delta < 0 ? `Worse by ${-delta}` : 'No change';
  const ChangeIcon = delta === null || delta === 0 ? Minus : delta > 0 ? TrendingDown : TrendingUp;

  // Numbers only from complete data: half of it would show a wrong first or last pain.
  if (treatmentsQuery.isLoading || notesQuery.isLoading) {
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted">
        <Loader2 className="h-4 w-4 animate-spin text-grove" /> Loading progression...
      </Card>
    );
  }
  const failed = [treatmentsQuery, notesQuery].filter((q) => q.isError && !q.data);
  if (failed.length) {
    return <LoadError what="progression" onRetry={() => failed.forEach((q) => void q.refetch())} busy={failed.some((q) => q.isFetching)} />;
  }

  return (
    <div className="print-area space-y-5">
      {/* Printed reports must identify the patient. */}
      <p className="hidden text-sm text-ink print:block">
        <strong>{patientName || 'Patient'}</strong> · Progression report printed {dayText(new Date().toISOString())}
      </p>
      <div className="flex items-center justify-between gap-3 max-sm:flex-wrap">
        <div>
          <h3 className="font-display text-base font-bold text-ink">Clinical Progression</h3>
          <p className="text-xs text-muted">Pain trend from recorded sessions and SOAP assessments</p>
        </div>
        <Button variant="secondary" className="no-print shrink-0 whitespace-nowrap" onClick={() => window.print()}>
          <Printer className="h-4 w-4" />
          <span>Print / Save PDF</span>
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <KpiCard label="Sessions" value={sessions.length} icon={Activity} tone="teal" />
        <KpiCard label="Assessments" value={seesNotes ? assessments.length : 'N/A'} icon={ClipboardList} tone="info" />
        <KpiCard label="Initial pain" value={initialPain !== null ? `${initialPain}/10` : 'N/A'} icon={Activity} tone="danger" footer={first && <From reading={first} />} />
        <KpiCard label="Current pain" value={currentPain !== null ? `${currentPain}/10` : 'N/A'} icon={Activity} tone="grove" footer={last && <From reading={last} />} />
        <Card className="col-span-2 flex flex-col justify-between p-5 md:col-span-1">
          <span className="text-[12.5px] font-medium text-muted">Pain change</span>
          <div className="mt-3 flex items-center gap-2">
            <ChangeIcon className={delta !== null && delta > 0 ? 'h-5 w-5 text-ok' : delta !== null && delta < 0 ? 'h-5 w-5 text-danger' : 'h-5 w-5 text-muted'} />
            <Badge tone={delta === null || delta === 0 ? 'neutral' : delta > 0 ? 'ok' : 'danger'}>{changeLabel}</Badge>
          </div>
        </Card>
      </div>

      {readings.length > 0 && (
        <Card className="space-y-3 p-6">
          <h4 className="font-display text-sm font-bold text-ink">Pain values by date</h4>
          <ul className="divide-y divide-line-soft">
            {painByDay(readings).map((d) => (
              <li key={d.day} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 py-2 text-sm">
                <span className="w-28 shrink-0 text-xs font-semibold text-muted">{dayText(d.values[0].at)}</span>
                <span className="flex min-w-0 flex-wrap gap-x-4 gap-y-1">
                  {d.values.map((v) => (
                    <span key={v.id} className="text-ink-2">
                      <strong className="font-semibold tabular-nums text-ink">{v.score}/10</strong> {v.source}
                    </span>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card className="space-y-4 p-6">
        <h4 className="font-display text-sm font-bold text-ink">Baseline vs latest re-assessment</h4>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="space-y-2 rounded-xl border border-line bg-canvas p-4">
            <p className="text-[11px] font-bold uppercase tracking-wider text-grove">Initial SOAP assessment</p>
            <NoteSummary note={baseline} empty={seesNotes ? 'No SOAP assessment recorded yet.' : 'Ask your admin for access to SOAP notes.'} />
          </div>
          <div className="space-y-2 rounded-xl border border-logo-teal/30 bg-logo-teal-wash/50 p-4">
            <p className="text-[11px] font-bold uppercase tracking-wider text-logo-teal-ink">Latest re-assessment</p>
            <NoteSummary note={latestReassessment} empty={seesNotes ? 'No re-assessments recorded yet.' : 'Ask your admin for access to SOAP notes.'} />
          </div>
        </div>
      </Card>
    </div>
  );
}
