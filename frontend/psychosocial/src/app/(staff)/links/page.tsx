'use client';

import Link from 'next/link';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { toast } from 'sonner';
import { Ban, CheckCircle2, ChevronLeft, ChevronRight, Clock, Hourglass, ListChecks, Loader2, Lock, Send } from 'lucide-react';
import { api } from '@/lib/api';
import { formatDate, formatDateTime } from '@/lib/format';
import type { SentLink, SentLinkStatus } from '@/lib/types';
import { Badge, Button, PageHeader, SegmentGroup, SegmentTab } from '@/components/ui/brand';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { useCan, useMe } from '@/components/staff/session-context';
import { answersMessage } from '@/lib/answers-access';
import { EmptyState, NoAccess } from '@/components/screening/indicators';
import { LinkRequests, useLinkRequests } from '@/components/screening/LinkRequests';
import { DueList } from '@/components/screening/Schedules';
import { SendNewLink } from '@/components/screening/SendNewLink';
import { canSendNewLink } from '@/lib/link-actions';
import { useSubmitOnce } from '@/lib/use-submit-once';
import { statusInfo } from '@/lib/status-labels';

type Filter = 'all' | SentLinkStatus;

const FILTERS: { key: Filter; label: string; icon: React.ElementType }[] = [
  { key: 'all', label: 'All', icon: ListChecks },
  { key: 'pending', label: statusInfo('sentLink', 'pending').label, icon: Hourglass },
  { key: 'completed', label: statusInfo('sentLink', 'completed').label, icon: CheckCircle2 },
  { key: 'expired', label: statusInfo('sentLink', 'expired').label, icon: Clock },
  { key: 'cancelled', label: statusInfo('sentLink', 'cancelled').label, icon: Ban },
];

function StatusBadge({ status }: { status: SentLinkStatus }) {
  const s = statusInfo('sentLink', status);
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

const PAGE_SIZE = 25;
function Restricted() {
  const role = useMe().user.role;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted">
      <Lock className="h-3.5 w-3.5" aria-hidden="true" />
      {answersMessage(role)}
    </span>
  );
}

/**
 * Links: requests for a new link, screeners that are due again, and every
 * link the clinic sent, with its status only (founders' decision F3 =
 * enhanced 3A). Staff who send links work from here: they see who has not
 * answered yet, cancel a link nobody opened and send a new one. Scores,
 * answers and flags never reach this page; the API does not send them.
 */
export default function SentLinksPage() {
  const canAssign = useCan('screening.assign');
  const canView = useCan('screening.view');
  const canSeePatients = useCan('patients.view');
  const qc = useQueryClient();
  const [filter, setFilter] = useState<Filter>('all');
  const [page, setPage] = useState(1);

  const requests = useLinkRequests();
  const asked = new Set((requests.data ?? []).map((r) => r.assignment_id));

  const query = useQuery({
    queryKey: ['sent-links', filter, page],
    enabled: canAssign,
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
      if (filter !== 'all') params.set('status', filter);
      return api.getPage<SentLink[]>(`/psychosocial/assignments?${params}`);
    },
  });

  const [asking, setAsking] = useState<SentLink | null>(null);
  const cancel = useMutation({
    mutationFn: (id: string) => api.post(`/psychosocial/assignments/${id}/cancel`),
    onSuccess: () => {
      toast.success('Link cancelled. The patient can no longer open it.');
      setAsking(null);
      qc.invalidateQueries({ queryKey: ['sent-links'] });
    },
    // The dialog stays open with the message; the list may be out of date.
    onError: () => qc.invalidateQueries({ queryKey: ['sent-links'] }),
  });
  const cancelOnce = useSubmitOnce<string>(cancel.mutate);

  if (!canAssign) return <NoAccess what="sent links" />;

  const rows = query.data?.data ?? [];
  const total = query.data?.meta?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  function patientCell(r: SentLink) {
    return canSeePatients ? (
      <Link href={`/patients/${r.patient_id}`} className="font-semibold text-ink hover:underline [overflow-wrap:anywhere]">
        {r.patient_name}
      </Link>
    ) : (
      <span className="font-semibold text-ink [overflow-wrap:anywhere]">{r.patient_name}</span>
    );
  }

  function action(r: SentLink) {
    const buttons = [
      r.can_cancel ? (
        <Button
          key="cancel"
          variant="secondary"
          className="h-9"
          onClick={() => setAsking(r)}
          aria-label={`Cancel link for ${r.patient_name}`}
        >
          Cancel link
        </Button>
      ) : null,
      canSendNewLink(r) ? <SendNewLink key="new" link={r} /> : null,
    ].filter(Boolean);
    if (buttons.length > 0) return <div className="flex flex-wrap justify-end gap-2">{buttons}</div>;
    if (r.status === 'completed') {
      return canView && canSeePatients ? (
        <Link href={`/patients/${r.patient_id}`} className="text-sm font-semibold text-grove hover:underline">
          Open results
        </Link>
      ) : (
        <Restricted />
      );
    }
    return null;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Links"
        subtitle="Follow every screener link the clinic has sent, and send a new one when a link stops working. Results are not shown here."
      />

      <LinkRequests />

      <section aria-labelledby="due-h" className="space-y-3">
        <div>
          <h2 id="due-h" className="font-display text-[15.5px] font-bold text-ink">
            Due list
          </h2>
          <p className="text-sm text-muted">Screeners set to repeat that are ready to send again.</p>
        </div>
        <DueList />
      </section>

      <section aria-labelledby="all-links-h" className="space-y-3">
      <h2 id="all-links-h" className="font-display text-[15.5px] font-bold text-ink">
        All links
      </h2>
      <SegmentGroup role="group" aria-label="Filter links">
        {FILTERS.map((f) => (
          <SegmentTab
            key={f.key}
            active={filter === f.key}
            icon={f.icon}
            onClick={() => {
              setFilter(f.key);
              setPage(1);
            }}
          >
            {f.label}
          </SegmentTab>
        ))}
      </SegmentGroup>

      {query.isPending ? (
        <div className="flex justify-center py-16">
          <Loader2 className="h-6 w-6 animate-spin text-grove" aria-label="Loading" />
        </div>
      ) : query.isError ? (
        <EmptyState icon={Send} title="Could not load sent links" action={<Button onClick={() => query.refetch()}>Try again</Button>}>
          {query.error.message}
        </EmptyState>
      ) : rows.length === 0 ? (
        <EmptyState icon={Send} title="No links here">
          Links sent from a patient&apos;s page show here with their status.
        </EmptyState>
      ) : (
        // The table needs about 900 px beside the menu, so tablets and small laptops get the list.
        <div className="overflow-hidden rounded-2xl border border-line bg-card shadow-card">
          <table className="hidden w-full text-left text-sm xl:table">
            <caption className="sr-only">Sent links</caption>
            <thead className="border-b border-line bg-canvas/60 text-xs font-semibold text-muted">
              <tr>
                <th scope="col" className="px-5 py-3">Patient</th>
                <th scope="col" className="px-5 py-3">Screeners</th>
                <th scope="col" className="px-5 py-3">Sent</th>
                <th scope="col" className="px-5 py-3">Status</th>
                <th scope="col" className="px-5 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-soft">
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="px-5 py-3.5">{patientCell(r)}</td>
                  <td className="px-5 py-3.5 font-medium text-ink-2">{r.screeners.join(', ')}</td>
                  <td className="px-5 py-3.5 text-[13px] text-muted">
                    <span className="tabular-nums">{formatDate(r.sent_at)}</span>
                    {r.sent_by_name ? <span className="block text-xs">by {r.sent_by_name}</span> : null}
                  </td>
                  <td className="px-5 py-3.5">
                    <StatusBadge status={r.status} />
                    {r.status === 'pending' ? (
                      <span className="block pt-1 text-xs text-muted">Works until {formatDateTime(r.expires_at)}</span>
                    ) : null}
                    {asked.has(r.id) ? (
                      <span className="block pt-1.5">
                        <Badge tone="active">New link requested</Badge>
                      </span>
                    ) : null}
                  </td>
                  <td className="px-5 py-3.5 text-right">{action(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <ul className="divide-y divide-line-soft xl:hidden">
            {rows.map((r) => (
              <li key={r.id} className="space-y-2 px-4 py-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p>{patientCell(r)}</p>
                    <p className="text-xs text-muted">
                      {r.screeners.join(', ')} · sent {formatDate(r.sent_at)}
                      {r.sent_by_name ? ` by ${r.sent_by_name}` : ''}
                    </p>
                  </div>
                  <span className="max-w-[6.75rem] shrink-0 md:max-w-none">
                    <StatusBadge status={r.status} />
                  </span>
                </div>
                {asked.has(r.id) ? <Badge tone="active">New link requested</Badge> : null}
                {action(r)}
              </li>
            ))}
          </ul>

          {pages > 1 ? (
            <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-muted">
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

      {asking ? (
        <ConfirmDialog
          title="Cancel this link?"
          keepLabel="Keep link"
          confirmLabel="Cancel link"
          busy={cancel.isPending}
          error={cancel.error?.message}
          onConfirm={() => cancelOnce(asking.id)}
          onClose={() => {
            setAsking(null);
            cancel.reset();
          }}
        >
          The {asking.screeners.join(' and ')} link sent to {asking.patient_name} will stop working. You can send a new
          screener later.
        </ConfirmDialog>
      ) : null}
    </div>
  );
}
