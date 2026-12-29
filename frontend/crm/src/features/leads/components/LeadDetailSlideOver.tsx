'use client';

import React from 'react';
import Link from 'next/link';
import { Pencil, UserCheck, UserRound } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Button, buttonVariants } from '../../../components/ui/brand';
import { displayPhone } from '../../../lib/phone';
import type { Lead } from '../../../types/api';
import { useLead } from '../api';
import { formatCreated, isActiveLead, isConverted, isLost, leadSourceLabel, STAGE_LABEL } from '../leadView';
import { lostReasonLabel } from '../lostReasons';
import { LoadError } from './LoadError';

interface LeadDetailSlideOverProps {
  /** The row the person clicked; shown at once, then replaced by a fresh copy. */
  row: Lead;
  assigneeName?: string;
  canEdit: boolean;
  canConvert: boolean;
  canOpenPatient: boolean;
  onClose: () => void;
  onEdit: (lead: Lead) => void;
  onConvert: (lead: Lead) => void;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[7rem_minmax(0,1fr)] gap-3 py-2.5">
      <dt className="text-xs font-semibold text-muted">{label}</dt>
      <dd className="text-sm text-ink [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/** Everything that is saved about one lead. A lead that became a patient can be read here, not changed. */
export function LeadDetailSlideOver({
  row,
  assigneeName,
  canEdit,
  canConvert,
  canOpenPatient,
  onClose,
  onEdit,
  onConvert,
}: LeadDetailSlideOverProps) {
  const query = useLead(row);
  const lead = query.data ?? row;
  const converted = isConverted(lead);
  const none = <span className="text-muted">Not given</span>;

  if (query.isError && (query.error as { response?: { status?: number } } | null)?.response?.status === 404) {
    return (
      <SlideOver isOpen onClose={onClose} title="Lead" subtitle={row.name}>
        <p className="text-sm text-ink-2">This lead was not found. It may have been removed.</p>
      </SlideOver>
    );
  }

  return (
    <SlideOver isOpen onClose={onClose} title="Lead" subtitle={STAGE_LABEL[lead.stage]}>
      {converted && (
        <div className="space-y-3 rounded-xl border border-ok/25 bg-ok-wash p-3 text-sm text-ink">
          <p>
            {lead.converted_patient_id
              ? 'This lead is now a patient. The details below stay as they were.'
              : 'This lead is marked as converted.'}
          </p>
          {lead.converted_patient_id && canOpenPatient && (
            <Link href={`/patients/${lead.converted_patient_id}`} className={buttonVariants({ variant: 'secondary' })}>
              <UserRound className="h-4 w-4" aria-hidden="true" />
              Open patient
            </Link>
          )}
        </div>
      )}

      {query.isError && (
        <LoadError what="the newest version of this lead" onRetry={() => query.refetch()} retrying={query.isFetching} className="py-2" />
      )}

      <dl className="divide-y divide-line-soft">
        <Row label="Name">
          <span className="font-semibold">{lead.name}</span>
        </Row>
        <Row label="Phone">{displayPhone(lead.phone)}</Row>
        <Row label="Email">{lead.email || none}</Row>
        <Row label="Source">{leadSourceLabel(lead.source) || none}</Row>
        <Row label="Stage">{STAGE_LABEL[lead.stage]}</Row>
        {isLost(lead) && (
          <Row label="Reason lost">
            {lostReasonLabel(lead.lost_reason) || none}
            {lead.lost_remark && <span className="mt-0.5 block whitespace-pre-wrap text-ink-2">{lead.lost_remark}</span>}
          </Row>
        )}
        {assigneeName && <Row label="Assigned to">{assigneeName}</Row>}
        <Row label="Added on">{formatCreated(lead.created_at)}</Row>
        <Row label="Notes">{lead.notes ? <span className="whitespace-pre-wrap">{lead.notes}</span> : none}</Row>
      </dl>

      <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-4">
        <Button type="button" variant="ghost" onClick={onClose}>
          Close
        </Button>
        {canConvert && isActiveLead(lead) && (
          <Button type="button" variant="secondary" onClick={() => onConvert(lead)}>
            <UserCheck className="h-4 w-4" aria-hidden="true" />
            Convert to patient
          </Button>
        )}
        {canEdit && !converted && (
          <Button type="button" onClick={() => onEdit(lead)}>
            <Pencil className="h-4 w-4" aria-hidden="true" />
            Edit
          </Button>
        )}
      </div>
    </SlideOver>
  );
}
