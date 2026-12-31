import React from 'react';
import { Loader2 } from 'lucide-react';
import { Badge, Button } from '@/components/ui/brand';
import { formatPaise } from '@/features/marketplace/money';
import { formatDateTime } from '@/lib/format';
import type { PaymentRefund, RefundDecision } from '@/lib/platform-api/types';
import { refundStatus } from './labels';

/** One refund of a payment. Only a manager gets buttons; everybody sees where it stands. */
export function RefundRow({
  refund,
  decisionText,
  canManage,
  busy,
  checking,
  checked,
  onCheck,
  onDecide,
}: {
  refund: PaymentRefund;
  /** The server's sentence for a refund that needs a decision. */
  decisionText?: string;
  canManage: boolean;
  /** A request runs, or the payment is being loaded again. */
  busy: boolean;
  checking: boolean;
  /** What the last "Check again" of this refund said. */
  checked?: string;
  onCheck: () => void;
  onDecide: (action: RefundDecision) => void;
}) {
  const status = refundStatus(refund.status);
  const open = refund.status !== 'processed' && refund.status !== 'failed';
  return (
    <li className="rounded-xl border border-line p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold tabular-nums text-ink">{formatPaise(refund.amount_paise)}</span>
        <Badge tone={status.tone}>{status.label}</Badge>
      </div>
      <p className="mt-1.5 break-words text-ink-2">{refund.reason}</p>
      <p className="mt-1.5 break-words text-xs text-muted">
        {[formatDateTime(refund.created_at), refund.operator_name, refund.credit_note_number ? `Credit note ${refund.credit_note_number}` : null, refund.razorpay_refund_id]
          .filter(Boolean)
          .join(' · ')}
      </p>
      {refund.needs_decision ? (
        <p className="mt-1.5 text-xs font-medium text-warn">{decisionText}</p>
      ) : refund.status === 'requested' ? (
        <p className="mt-1.5 text-xs font-medium text-warn">We keep checking with Razorpay. Please do not refund this in the Razorpay dashboard as well.</p>
      ) : null}
      {checked && checked !== decisionText ? (
        <p role="status" className="mt-1.5 text-xs font-medium text-ink-2">
          {checked}
        </p>
      ) : null}
      {canManage && open ? (
        <div className="mt-3 flex flex-wrap gap-2.5">
          {refund.needs_decision ? (
            <>
              <Button type="button" variant="secondary" onClick={() => onDecide('send')} disabled={busy}>
                Send it as well
              </Button>
              <Button type="button" variant="secondary" onClick={() => onDecide('drop')} disabled={busy}>
                Do not send it
              </Button>
            </>
          ) : (
            <Button type="button" variant="secondary" onClick={onCheck} disabled={busy}>
              {checking ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Check again
            </Button>
          )}
        </div>
      ) : null}
    </li>
  );
}
