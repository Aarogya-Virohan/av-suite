'use client';

import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { CheckCircle2, ChevronLeft, ChevronRight, ClipboardList, Clock, Hourglass, Loader2 } from 'lucide-react';
import { api } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatDate } from '@/lib/format';
import type { SessionStatus, WorklistRow } from '@/lib/types';
import { Button, buttonVariants, PageHeader, SegmentGroup, SegmentTab } from '@/components/ui/brand';
import { useCan, useMe } from '@/components/staff/session-context';
import { ANSWERS_TITLE, answersMessage } from '@/lib/answers-access';
import {
  EmptyState,
  FlagChips,
  NoAccess,
  SessionStatusBadge,
  SeverityIndicator,
} from '@/components/screening/indicators';
import { PriorityReview } from '@/components/screening/PriorityReview';
import { statusInfo } from '@/lib/status-labels';

type View = 'in_progress' | 'pending' | 'completed';

const VIEWS: { key: View; label: string; icon: React.ElementType; status: SessionStatus }[] = [
  { key: 'in_progress', label: statusInfo('session', 'in_progress').label, icon: Hourglass, status: 'in_progress' },
  { key: 'pending', label: statusInfo('session', 'pending').label, icon: Clock, status: 'pending' },
  { key: 'completed', label: statusInfo('session', 'completed').label, icon: CheckCircle2, status: 'completed' },
];

const PAGE_SIZE = 20;

function ResultCell({ row }: { row: WorklistRow }) {
  const s = row.session;
  if (s.status !== 'completed') {
    return (
      <span className="block text-[13px] text-muted">
        {s.answered_count} of {s.total_items} answered
      </span>
    );
  }
  return (
    <span className="flex flex-col gap-1">
      {s.scales.map((scale) => (
        <span key={scale.scale_id} className="flex items-center gap-2">
          {s.scales.length > 1 ? <span className="w-20 text-xs text-muted">{scale.label}</span> : null}
          <SeverityIndicator instrumentId={s.instrument_id} scale={scale} size="sm" />
        </span>
      ))}
    </span>
  );
}

/** Rows of screenings: a table on wide screens, a list on phones. */
function WorklistTable({ rows, caption }: { rows: WorklistRow[]; caption: string }) {
  return (
    // The table needs about 900 px beside the menu, so tablets and small laptops get the list.
    <div className="overflow-hidden rounded-2xl border border-line bg-card shadow-card">
      <table className="hidden w-full text-left text-sm xl:table">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-line bg-canvas/60 text-xs font-semibold text-muted">
          <tr>
            <th scope="col" className="px-5 py-3">Patient</th>
            <th scope="col" className="px-5 py-3">Screener</th>
            <th scope="col" className="px-5 py-3">Status</th>
            <th scope="col" className="px-5 py-3">Result</th>
            <th scope="col" className="px-5 py-3">Flags</th>
            <th scope="col" className="px-5 py-3 text-right">Date</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line-soft">
          {rows.map((row) => {
            const s = row.session;
            const risky = s.risk_item_flag || s.partial_risk;
            return (
              <tr key={s.id} className={cn('group relative transition-colors hover:bg-canvas/70', risky && 'bg-danger-wash/40')}>
                <td className={cn('px-5 py-3.5', risky && 'border-l-4 border-danger')}>
                  <Link href={`/sessions/${s.id}`} className="[overflow-wrap:anywhere] font-semibold text-ink after:absolute after:inset-0 focus:outline-none">
                    {row.patient_name}
                  </Link>
                </td>
                <td className="px-5 py-3.5 font-medium text-ink-2">{s.short_name}</td>
                <td className="px-5 py-3.5">
                  <SessionStatusBadge status={s.status} linkStatus={row.assignment_effective_status} />
                </td>
                <td className="px-5 py-3.5">
                  <ResultCell row={row} />
                </td>
                <td className="px-5 py-3.5">
                  <FlagChips referral={s.referral_flag} risk={s.risk_item_flag} partialRisk={s.partial_risk} />
                </td>
                <td className="px-5 py-3.5 text-right text-[13px] text-muted tabular-nums">
                  {formatDate(s.completed_at ?? s.started_at ?? s.created_at)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <ul className="divide-y divide-line-soft xl:hidden">
        {rows.map((row) => {
          const s = row.session;
          const risky = s.risk_item_flag || s.partial_risk;
          return (
            <li key={s.id} className={cn(risky && 'border-l-4 border-danger bg-danger-wash/40')}>
              <Link href={`/sessions/${s.id}`} className="block space-y-2 px-4 py-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-semibold text-ink [overflow-wrap:anywhere]">{row.patient_name}</p>
                    <p className="text-xs text-muted">
                      {s.short_name} · {formatDate(s.completed_at ?? s.started_at ?? s.created_at)}
                    </p>
                  </div>
                  <span className="shrink-0">
                    <SessionStatusBadge status={s.status} linkStatus={row.assignment_effective_status} />
                  </span>
                </div>
                <ResultCell row={row} />
                <FlagChips referral={s.referral_flag} risk={s.risk_item_flag} partialRisk={s.partial_risk} />
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** A named list with its own heading, an empty line and a retry. */
function NamedList({
  id,
  title,
  hint,
  empty,
  query,
}: {
  id: string;
  title: string;
  hint: string;
  empty: string;
  query: { isPending: boolean; isError: boolean; error: Error | null; data?: WorklistRow[]; refetch: () => unknown };
}) {
  const rows = query.data ?? [];
  return (
    <section aria-labelledby={id} className="space-y-3">
      <div>
        <h2 id={id} className="font-display text-[15.5px] font-bold text-ink">
          {title}
        </h2>
        <p className="text-sm text-muted">{hint}</p>
      </div>
      {query.isPending ? (
        <Loader2 className="h-5 w-5 animate-spin text-grove" aria-label="Loading" />
      ) : query.isError ? (
        <EmptyState icon={ClipboardList} title="Could not load this list" action={<Button onClick={() => query.refetch()}>Try again</Button>}>
          {query.error?.message}
        </EmptyState>
      ) : rows.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line bg-card/60 p-5 text-sm text-muted">{empty}</p>
      ) : (
        <WorklistTable rows={rows} caption={title} />
      )}
    </section>
  );
}

/**
 * To review: what a provider has to look at (Priority review, results to
 * review, answers not yet submitted), then every other screening by state.
 * Link requests and the Due list live on Links.
 */
export default function SessionsPage() {
  const canView = useCan('screening.view');
  const canSeePatients = useCan('patients.view');
  const canLoad = canView && canSeePatients;
  const canAssign = useCan('screening.assign');
  const role = useMe().user.role;
  const [picked, setPicked] = useState<View | null>(null);
  const [page, setPage] = useState(1);

  const flagged = useQuery({
    queryKey: ['worklist', 'flagged'],
    enabled: canLoad,
    queryFn: async () => (await api.getPage<WorklistRow[]>('/psychosocial/sessions?status=completed&flagged=true&page_size=100')).data,
  });
  // A patient who answered PHQ-9 item 9 and closed the page: the backend works out partial_risk per row.
  const unsubmitted = useQuery({
    queryKey: ['worklist', 'unsubmitted'],
    enabled: canLoad,
    queryFn: async () =>
      (await api.getPage<WorklistRow[]>('/psychosocial/sessions?status=in_progress&page_size=100')).data.filter((r) => r.session.partial_risk),
  });
  // Which tabs have something, asked once: the page opens on the first one that is
  // not empty, and later updates never move a person to another tab.
  const firstView = useQuery({
    queryKey: ['screenings-first-view'],
    enabled: canLoad && picked === null,
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
    queryFn: async (): Promise<View> => {
      for (const v of VIEWS) {
        const res = await api.getPage<WorklistRow[]>(`/psychosocial/sessions?page=1&page_size=1&status=${v.status}`);
        if ((res.meta?.total ?? 0) > 0) return v.key;
      }
      return VIEWS[0].key;
    },
  });
  const view: View | null = picked ?? firstView.data ?? (firstView.isError ? VIEWS[0].key : null);
  const active = VIEWS.find((v) => v.key === view) ?? VIEWS[0];
  const others = useQuery({
    queryKey: ['worklist', active.key, page],
    enabled: canLoad && view !== null,
    queryFn: () => api.getPage<WorklistRow[]>(`/psychosocial/sessions?${new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE), status: active.status })}`),
  });

  if (!canView) {
    return (
      <div className="space-y-4">
        <NoAccess title={ANSWERS_TITLE} message={answersMessage(role)} />
        {canAssign ? (
          <p className="text-center">
            <Link href="/links" className={buttonVariants({ variant: 'secondary' })}>
              See links
            </Link>
          </p>
        ) : null}
      </div>
    );
  }

  // The lists name patients, so they need Patients access (same rule as the
  // server). The safety alert stays: someone has to call the patient.
  if (!canSeePatients) {
    return (
      <div className="space-y-4">
        <PriorityReview />
        <NoAccess what="patients" />
      </div>
    );
  }

  const rows = others.data?.data ?? [];
  const total = others.data?.meta?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-8">
      <PageHeader
        title="To review"
        subtitle="Results waiting for a provider, and answers the patient has not submitted yet."
      />

      <PriorityReview />

      <NamedList
        id="results-h"
        title="Results to review"
        hint="Submitted results with a referral flag or a risk answer."
        empty="Nothing to review right now."
        query={flagged}
      />

      <NamedList
        id="unsubmitted-h"
        title="Answered, not submitted"
        hint="The patient answered a question that needs a look, then left before submitting."
        empty="Nothing here right now."
        query={unsubmitted}
      />

      <section aria-labelledby="others-h" className="space-y-3">
        <h2 id="others-h" className="font-display text-[15.5px] font-bold text-ink">
          All screenings
        </h2>
        <SegmentGroup role="group" aria-label="Filter screenings">
          {VIEWS.map((v) => (
            <SegmentTab
              key={v.key}
              active={view === v.key}
              icon={v.icon}
              onClick={() => {
                setPicked(v.key);
                setPage(1);
              }}
            >
              {v.label}
            </SegmentTab>
          ))}
        </SegmentGroup>

        {others.isPending ? (
          <div className="flex justify-center py-12">
            <Loader2 className="h-6 w-6 animate-spin text-grove" aria-label="Loading" />
          </div>
        ) : others.isError ? (
          <EmptyState icon={ClipboardList} title="Could not load screenings" action={<Button onClick={() => others.refetch()}>Try again</Button>}>
            {others.error.message}
          </EmptyState>
        ) : rows.length === 0 ? (
          <EmptyState icon={ClipboardList} title="No screenings here yet">
            Send a screener from a patient’s page to get started.
          </EmptyState>
        ) : (
          <div className="space-y-0">
            <WorklistTable rows={rows} caption={active.label} />
            {pages > 1 ? (
              <div className="flex items-center justify-between px-1 py-3 text-sm text-muted">
                <span>
                  Page {page} of {pages}
                </span>
                <div className="flex gap-2">
                  <Button variant="secondary" className="h-9 px-3" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} aria-label="Previous page">
                    <ChevronLeft className="h-4 w-4" />
                  </Button>
                  <Button variant="secondary" className="h-9 px-3" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} aria-label="Next page">
                    <ChevronRight className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            ) : null}
          </div>
        )}
      </section>
    </div>
  );
}
