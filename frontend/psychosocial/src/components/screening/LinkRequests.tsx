'use client';

import Link from 'next/link';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { toast } from 'sonner';
import { Check, Loader2, MessageCircle } from 'lucide-react';
import { api } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import { dateText } from '@/lib/i18n';
import { useMessageLanguage } from '@/lib/i18n/use-message-language';
import type { LinkRequest, LinkRequestDecision } from '@/lib/types';
import { linkReopenedMessage, whatsappLink } from '@/lib/whatsapp';
import { Badge, Button, Card } from '@/components/ui/brand';
import { SlideOver } from '@/components/ui/SlideOver';
import { useCan, useMe } from '@/components/staff/session-context';
import { InfoNote } from './indicators';

/** Patients waiting for their link to work again. One shared, cached query. */
export function useLinkRequests() {
  const canAssign = useCan('screening.assign');
  return useQuery({
    queryKey: ['link-requests'],
    enabled: canAssign,
    queryFn: () => api.get<LinkRequest[]>('/psychosocial/link-requests'),
    refetchInterval: 30_000,
  });
}

function Approved({ decision }: { decision: LinkRequestDecision }) {
  const me = useMe();
  const { lang: patientLang, ready: langReady } = useMessageLanguage(decision.patient_language);
  const message = linkReopenedMessage({
    firstName: decision.patient_first_name,
    clinicName: me.active_workspace?.name ?? 'Your clinic',
    expires: dateText(patientLang, decision.expires_at, true),
    lang: patientLang,
  });
  const wa = langReady ? whatsappLink(decision.patient_phone, message) : null;
  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3 rounded-2xl bg-grove-wash p-4 text-ok">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-grove text-white">
          <Check className="h-5 w-5" aria-hidden="true" />
        </span>
        <div>
          <p className="font-display font-bold">The link is working again</p>
          <p className="text-sm text-ink-2">It works for 24 hours, until {formatDateTime(decision.expires_at)}.</p>
        </div>
      </div>
      <p className="text-sm text-ink-2">
        The patient uses the same link as before, and any answers already saved are still there. Please let them
        know.
      </p>
      {wa ? (
        <a
          href={wa}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-[10px] border border-grove-hover bg-grove bg-gradient-to-b from-[#22895f] to-grove px-4 text-sm font-semibold text-white shadow-primary hover:from-grove hover:to-grove-hover"
        >
          <MessageCircle className="h-4 w-4" aria-hidden="true" />
          Tell them on WhatsApp
        </a>
      ) : langReady ? (
        <InfoNote>No mobile number on file. Please let the patient know yourself.</InfoNote>
      ) : null}
      <div className="rounded-xl border border-line-soft bg-canvas/60 p-3 text-sm">
        <p className="font-semibold text-ink-2">Message</p>
        <p className="mt-2 whitespace-pre-line text-ink-2">{message}</p>
      </div>
    </div>
  );
}

/**
 * "New link" requests with Approve and Decline. Shows nothing when there is
 * nothing waiting. No results or answers appear here.
 */
export function LinkRequests({ patientId }: { patientId?: string }) {
  const canSeePatients = useCan('patients.view');
  const qc = useQueryClient();
  const requests = useLinkRequests();
  const [approved, setApproved] = useState<LinkRequestDecision | null>(null);

  const decide = useMutation({
    mutationFn: ({ id, approve }: { id: string; approve: boolean }) =>
      api.post<LinkRequestDecision>(`/psychosocial/link-requests/${id}/${approve ? 'approve' : 'decline'}`),
    onSuccess: (data) => {
      if (data.status === 'approved') setApproved(data);
      else toast.success('Request declined. The link stays closed.');
    },
    onError: (e: Error) => toast.error(e.message),
    onSettled: () => {
      for (const key of ['link-requests', 'sent-links', 'assignments', 'schedules', 'due', 'worklist']) {
        qc.invalidateQueries({ queryKey: [key] });
      }
    },
  });

  const rows = (requests.data ?? []).filter((r) => !patientId || r.patient_id === patientId);
  const busy = (id: string, approve: boolean) =>
    decide.isPending && decide.variables?.id === id && decide.variables.approve === approve;

  return (
    <>
      {rows.length > 0 ? (
        <Card className="overflow-hidden border-warn/40">
          <section aria-labelledby="link-requests-h">
            <div className="border-b border-warn/30 bg-warn-wash px-4 py-3 sm:px-5">
              <h2 id="link-requests-h" className="flex flex-wrap items-center gap-2 font-display text-[15.5px] font-bold text-ink">
                New link requests
                <Badge tone="warn">{rows.length} waiting</Badge>
              </h2>
              <p className="mt-0.5 text-sm text-ink-2">
                The link stopped working before the answers were sent. Approve to open it for 24 more hours.
              </p>
            </div>
            <ul className="divide-y divide-line-soft">
              {rows.map((r) => (
                <li key={r.id} className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
                  <div className="min-w-0">
                    {canSeePatients && !patientId ? (
                      <Link href={`/patients/${r.patient_id}`} className="font-semibold text-ink hover:underline [overflow-wrap:anywhere]">
                        {r.patient_name}
                      </Link>
                    ) : (
                      <p className="font-semibold text-ink [overflow-wrap:anywhere]">{r.patient_name}</p>
                    )}
                    <p className="text-xs text-muted">
                      {r.screeners.join(', ')} · sent {formatDateTime(r.sent_at)} · asked {formatDateTime(r.requested_at)}
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <Button
                      className="h-11 flex-1 sm:h-9 sm:flex-none"
                      onClick={() => decide.mutate({ id: r.id, approve: true })}
                      disabled={decide.isPending}
                      aria-label={`Approve new link for ${r.patient_name}`}
                    >
                      {busy(r.id, true) ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                      Approve
                    </Button>
                    <Button
                      variant="secondary"
                      className="h-11 flex-1 sm:h-9 sm:flex-none"
                      onClick={() => decide.mutate({ id: r.id, approve: false })}
                      disabled={decide.isPending}
                      aria-label={`Decline new link for ${r.patient_name}`}
                    >
                      {busy(r.id, false) ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                      Decline
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </Card>
      ) : null}
      <SlideOver isOpen={approved !== null} onClose={() => setApproved(null)} title="Request approved" subtitle={approved?.patient_name}>
        {approved ? <Approved decision={approved} /> : null}
      </SlideOver>
    </>
  );
}
