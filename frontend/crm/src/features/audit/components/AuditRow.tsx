'use client';

import React, { useId, useState } from 'react';
import { ArrowRight, ChevronDown } from 'lucide-react';
import { cn } from '../../../lib/cn';
import { AuditLog } from '../../../types/api';
import { auditTime, describeAudit } from '../describe';

/** Document numbers and Patient IDs stay on one line on a phone. */
const NUMBER = /((?:[A-Z0-9]{1,6}-)?(?:INV|RCP|RX|POS|PSY)-\d{4,6}(?:-\d{6})?|\b[A-Z0-9]{1,6}-\d{6}\b)/g;
const keepNumbers = (text: string) =>
  text.split(NUMBER).map((part, i) => (i % 2 ? <span key={i} className="whitespace-nowrap">{part}</span> : part));

/** One audit entry: a sentence, and the before and after values on request. */
export function AuditRow({ log }: { log: AuditLog }) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const line = describeAudit(log);

  return (
    <div className="min-w-0">
      {line.heading && <p className="break-words text-sm font-bold text-ink">{keepNumbers(line.heading)}</p>}
      <p className="break-words text-sm leading-relaxed text-ink-2">
        <span className="font-semibold text-ink">{line.actor}</span> {keepNumbers(line.action)}
        <span className="whitespace-nowrap tabular-nums text-muted"> · {auditTime(log.created_at)}</span>
      </p>
      {line.patient && <p className="mt-0.5 break-words text-xs text-muted">Patient: {keepNumbers(line.patient)}</p>}
      {line.changes.length > 0 && (
        <>
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            aria-controls={panel}
            className="mt-1 inline-flex cursor-pointer items-center gap-1 rounded text-xs font-semibold text-grove hover:text-grove-hover"
          >
            {open ? 'Hide details' : 'Show details'}
            <ChevronDown className={cn('h-3.5 w-3.5 transition-transform', open && 'rotate-180')} aria-hidden="true" />
          </button>
          {open && (
            <dl id={panel} className="mt-2 space-y-2 rounded-xl border border-line bg-canvas/60 px-3.5 py-3 text-xs">
              {line.changes.map((change, i) => (
                <div key={`${change.label}-${i}`} className="grid gap-0.5 sm:grid-cols-[180px_minmax(0,1fr)] sm:gap-3">
                  <dt className="font-semibold text-muted">{change.label}</dt>
                  <dd className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 break-words text-ink">
                    {change.before !== undefined && (
                      <>
                        <span className="break-words text-muted">{change.before}</span>
                        <ArrowRight className="h-3 w-3 shrink-0 text-muted" aria-label="changed to" />
                      </>
                    )}
                    <span className="break-words font-medium">{change.after}</span>
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </>
      )}
    </div>
  );
}
