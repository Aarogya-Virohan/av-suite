'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import { Button, Card } from '../../../../components/ui/brand';
import { hasCapability, usePermissionSubscription } from '../../../../config/permissions';
import { fetchAllPages } from '../../../../lib/paged';
import { formatMoney } from '../../../../lib/money';
import { APPOINTMENTS_QUERY_KEY } from '../../../../features/appointments/api';
import { useAssessments } from '../../../../features/assessments/api';
import { useInvoices } from '../../../../features/billing/api';
import { usePatientDocuments } from '../../../../features/patients/api';
import { usePrescriptions } from '../../../../features/prescriptions/api';
import { useTreatments } from '../../../../features/treatments/api';
import { dayKey, dayText, dayTimeText } from '../../../../features/treatments/when';
import type { Appointment } from '../../../../types/api';

export type TimelineTab = 'documents' | 'treatments' | 'soapNotes' | 'billing';

interface Entry {
  id: string;
  at: string;
  /** An invoice has a date only. */
  dateOnly?: boolean;
  title: string;
  detail?: string;
  /** Another page, or a tab of this one. */
  href?: string;
  external?: boolean;
  tab?: TimelineTab;
  noteId?: string;
}

const VISIT: Record<string, string> = { scheduled: 'Scheduled', completed: 'Completed', cancelled: 'Cancelled', no_show: 'Did not come' };
const INVOICE: Record<string, string> = {
  paid: 'Paid', partial: 'Partly paid', unpaid: 'Unpaid', issued: 'Unpaid', overdue: 'Unpaid', cancelled: 'Cancelled', draft: 'Not issued',
};
const STEP = 30;
const line = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(' · ');
const LINK = 'cursor-pointer text-left font-semibold text-ink underline-offset-2 [overflow-wrap:anywhere] hover:text-grove hover:underline';

/**
 * Everything recorded for the patient, newest first (LIVE-D1). Each list is
 * asked for only when this user may see it, with the same hooks as the tabs.
 */
export function Timeline({
  patientId,
  createdAt,
  products,
  exercisesHref,
  onOpen,
}: {
  patientId: string;
  createdAt: string;
  /** Tools of the clinic; undefined while unknown, then prescriptions are left out. */
  products: Set<string> | undefined;
  /** The Exercise Library with this patient, when the user may open it. */
  exercisesHref: string | null;
  onOpen: (tab: TimelineTab, noteId?: string) => void;
}) {
  usePermissionSubscription();
  const [shown, setShown] = useState(STEP);
  const only = (allowed: boolean) => (allowed ? patientId : '');

  const seesVisits = hasCapability('appointments.view');
  const visits = useQuery({
    queryKey: [...APPOINTMENTS_QUERY_KEY, 'patient', patientId],
    queryFn: () => fetchAllPages<Appointment>('/appointments', { patient: patientId }),
    enabled: seesVisits,
  });
  const notes = useAssessments(only(hasCapability('assessments.view')));
  const sessions = useTreatments(only(hasCapability('treatments.view')));
  const prescriptions = usePrescriptions(patientId, hasCapability('prescriptions.view') && !!products?.has('exercise-prescription'));
  const invoices = useInvoices(hasCapability('invoices.view'), { patientId });
  const documents = usePatientDocuments(only(hasCapability('documents.view')));

  const sources = [
    { what: 'visits', query: visits },
    { what: 'SOAP notes', query: notes },
    { what: 'treatment sessions', query: sessions },
    { what: 'prescriptions', query: prescriptions },
    { what: 'invoices', query: invoices },
    { what: 'documents', query: documents },
  ];
  const loading = sources.some((s) => s.query.isLoading);
  const failed = sources.filter((s) => s.query.isError && !s.query.data);

  const entries: Entry[] = [
    ...(visits.data ?? []).map((v): Entry => ({
      id: v.id,
      at: v.scheduled_at,
      title: 'Visit',
      detail: line(VISIT[v.status], v.therapist_name),
      href: `/appointments?date=${dayKey(v.scheduled_at)}`,
    })),
    ...(notes.data?.data ?? []).map((n): Entry => ({
      id: n.id,
      at: n.created_at,
      title: n.is_reassessment ? 'Re-assessment' : 'SOAP note',
      detail: line(n.finalized ? 'Finalized' : 'Draft', n.diagnosis, n.author_name && `Written by ${n.author_name}`, n.finished_by_name && `Finished by ${n.finished_by_name}`),
      tab: 'soapNotes',
      noteId: n.id,
    })),
    ...((sessions.data?.data ?? []) as { id: string; treatment_date: string; treatment?: string; pain_score?: number | null }[]).map(
      (s): Entry => ({
        id: s.id,
        at: s.treatment_date,
        title: 'Treatment session',
        detail: line(s.treatment?.trim(), s.pain_score != null && `Pain ${s.pain_score}/10`),
        tab: 'treatments',
      }),
    ),
    ...((prescriptions.data ?? []) as { id: string; created_at: string; number?: string | null; items?: unknown[] }[]).map((p): Entry => ({
      id: p.id,
      at: p.created_at,
      title: 'Exercise prescription',
      detail: line(p.number, p.items?.length ? `${p.items.length} ${p.items.length === 1 ? 'exercise' : 'exercises'}` : ''),
      ...(exercisesHref ? { href: exercisesHref, external: true } : {}),
    })),
    ...(invoices.data ?? []).map((i): Entry => ({
      id: i.id,
      at: i.issue_date,
      dateOnly: true,
      title: `Invoice ${i.invoice_number}`,
      detail: line(formatMoney(String(i.total_amount)), INVOICE[i.status]),
      tab: 'billing',
    })),
    ...((documents.data?.items ?? []) as { id: string; created_at: string; label: string; uploaded_by_name?: string | null }[]).map(
      (d): Entry => ({
        id: d.id,
        at: d.created_at,
        title: d.label,
        detail: line('Document', d.uploaded_by_name && `uploaded by ${d.uploaded_by_name}`),
        tab: 'documents',
      }),
    ),
    { id: 'created', at: createdAt, title: 'Patient record created' },
  ].sort((a, b) => (new Date(b.at).getTime() || 0) - (new Date(a.at).getTime() || 0));

  return (
    <Card className="space-y-4 p-6">
      <h3 className="font-display text-base font-bold text-ink">Patient Activity Timeline</h3>
      {failed.map(({ what, query }) => (
        <div key={what} role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-canvas px-4 py-2 text-sm text-ink-2">
          <span>Could not load {what}.</span>
          <Button type="button" variant="secondary" disabled={query.isFetching} onClick={() => void query.refetch()}>
            Try again
          </Button>
        </div>
      ))}
      {loading ? (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin text-grove" /> Loading timeline...
        </p>
      ) : (
        <ol className="space-y-4">
          {entries.slice(0, shown).map((e) => (
            <li key={`${e.title}-${e.id}`} className="flex items-start gap-3">
              <span className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full bg-logo-teal ring-4 ring-logo-teal-wash" aria-hidden="true" />
              <div className="min-w-0 text-[13px] text-ink-2">
                <p className="text-xs text-muted">{e.dateOnly ? dayText(e.at) : dayTimeText(e.at)}</p>
                {e.href && !e.external ? (
                  <Link href={e.href} className={LINK}>{e.title}</Link>
                ) : e.href ? (
                  <a href={e.href} className={LINK}>{e.title}</a>
                ) : e.tab ? (
                  <button type="button" onClick={() => onOpen(e.tab!, e.noteId)} className={LINK}>{e.title}</button>
                ) : (
                  <p className="font-semibold text-ink">{e.title}</p>
                )}
                {e.detail && <p className="line-clamp-2 [overflow-wrap:anywhere]">{e.detail}</p>}
              </div>
            </li>
          ))}
        </ol>
      )}
      {!loading && entries.length > shown && (
        <Button type="button" variant="secondary" onClick={() => setShown((n) => n + STEP)}>
          Show older ({entries.length - shown})
        </Button>
      )}
    </Card>
  );
}
