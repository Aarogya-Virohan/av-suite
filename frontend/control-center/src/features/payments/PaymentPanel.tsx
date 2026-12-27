'use client';

import React, { useCallback, useState } from 'react';
import Link from 'next/link';
import { Loader2 } from 'lucide-react';
import { ReasonActionSlideOver } from '@/components/forms/ReasonActionSlideOver';
import { Badge, Button } from '@/components/ui/brand';
import { ErrorCard } from '@/components/ui/ErrorCard';
import { SlideOver } from '@/components/ui/SlideOver';
import { formatPaise } from '@/features/marketplace/money';
import { formatDate, formatDateTime } from '@/lib/format';
import { errorMessage } from '@/lib/platform-api/errors';
import type { PaymentDetail, PaymentRefund } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';
import { usePayment, useStopAutoDebit } from './hooks';
import { NO_CLINIC, PAYMENT_STATUS_LABEL, PAYMENT_STATUS_TONE, refundStatus } from './labels';
import { RefundForm } from './RefundForm';

type Mode = 'detail' | 'refund' | 'stop';
interface Notice {
  text: string;
  tone: 'done' | 'look';
}

/** One payment: what happened, what was given back, and for an Owner the refund. */
export function PaymentPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const canManage = useCan('platform.payments.manage');
  const query = usePayment(id);
  const stop = useStopAutoDebit(id);
  const [mode, setMode] = useState<Mode>('detail');
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const payment = query.data;

  const back = useCallback(() => {
    if (!pending) setMode('detail');
  }, [pending]);
  const show = (next: Notice) => {
    setNotice(next);
    setMode('detail');
  };
  const open = (next: Mode) => {
    setNotice(null);
    stop.reset();
    setMode(next);
  };

  const name = payment ? (payment.clinic_name ?? NO_CLINIC) : 'Payment';
  if (payment && canManage && mode === 'stop') {
    return (
      <ReasonActionSlideOver
        isOpen
        onClose={back}
        title="Stop the auto-debit"
        subtitle={name}
        description="Razorpay takes no more money for this plan. Access keeps the end date it has now."
        confirmLabel="Stop the auto-debit"
        isPending={stop.isPending}
        serverError={stop.isError ? errorMessage(stop.error) : null}
        onConfirm={(reason) =>
          stop.mutate(reason, { onSuccess: (r) => show({ text: r.message, tone: r.auto_debit === 'still_running' ? 'look' : 'done' }) })
        }
      />
    );
  }

  const refunding = payment && canManage && mode === 'refund';
  return (
    <SlideOver
      isOpen
      onClose={refunding ? back : onClose}
      title={refunding ? 'Refund' : name}
      subtitle={payment ? `${refunding ? `${name} · ` : ''}${formatPaise(payment.amount_paise)} · ${formatDateTime(payment.date)}` : undefined}
    >
      {refunding ? (
        <RefundForm
          payment={payment}
          onPendingChange={setPending}
          onDone={(r) => show({ text: r.message, tone: r.auto_debit === 'still_running' || r.refund_status === 'requested' ? 'look' : 'done' })}
          onLookAgain={(text) => show({ text, tone: 'look' })}
          onCancel={back}
        />
      ) : payment ? (
        <>
          {notice ? (
            <p
              role="status"
              className={
                notice.tone === 'done'
                  ? 'rounded-xl border border-ok/20 bg-ok-wash p-4 text-sm text-ok'
                  : 'rounded-xl border border-warn/20 bg-warn-wash p-4 text-sm text-warn'
              }
            >
              {notice.text}
            </p>
          ) : null}
          <Detail payment={payment} />
          {canManage && (payment.can_refund || payment.auto_debit_runs) ? (
            <div className="flex flex-wrap justify-end gap-2.5 border-t border-line pt-5">
              {payment.auto_debit_runs && payment.attention.some((a) => a.code === 'auto_debit_running') ? (
                <Button type="button" variant="secondary" onClick={() => open('stop')}>
                  Stop the auto-debit
                </Button>
              ) : null}
              {payment.can_refund ? (
                <Button type="button" onClick={() => open('refund')} disabled={query.isFetching}>
                  Refund
                </Button>
              ) : null}
            </div>
          ) : null}
        </>
      ) : query.isError ? (
        <ErrorCard message={errorMessage(query.error, 'Could not load this payment.')} onRetry={() => query.refetch()} />
      ) : (
        <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted">
          <Loader2 className="h-5 w-5 animate-spin text-grove" />
          Loading the payment...
        </div>
      )}
    </SlideOver>
  );
}

function Detail({ payment }: { payment: PaymentDetail }) {
  return (
    <>
      {payment.attention.length > 0 ? (
        <ul className="space-y-1.5 rounded-xl border border-warn/20 bg-warn-wash p-4 text-sm text-warn">
          {payment.attention.map((a) => (
            <li key={a.code}>{a.text}</li>
          ))}
        </ul>
      ) : null}

      <dl className="grid grid-cols-1 gap-x-6 gap-y-4 text-sm sm:grid-cols-2">
        <Row label="Clinic">
          {payment.clinic_id ? (
            <Link href={`/clinics/${payment.clinic_id}`} className="font-medium text-grove hover:text-grove-hover">
              {payment.clinic_name}
            </Link>
          ) : (
            NO_CLINIC
          )}
        </Row>
        {payment.email ? <Row label="Paid by">{payment.email}</Row> : null}
        <Row label="Status">
          <Badge tone={PAYMENT_STATUS_TONE[payment.status]}>{PAYMENT_STATUS_LABEL[payment.status]}</Badge>
        </Row>
        <Row label="Plan">{payment.plan_name ?? '-'}</Row>
        <Row label="Tools">{payment.tools.join(', ') || '-'}</Row>
        <Row label="Amount">{formatPaise(payment.amount_paise)}</Row>
        <Row label="Refunded">
          {formatPaise(payment.refunded_paise)}
          {payment.open_refund_paise > 0 ? <span className="block text-xs text-muted">{formatPaise(payment.open_refund_paise)} more is on its way</span> : null}
        </Row>
        <Row label="Paid until">{formatDate(payment.paid_until)}</Row>
        <Row label="Auto-debit">{payment.auto_debit_runs ? 'Runs' : 'Stopped'}</Row>
        <Row label="Invoice number">{payment.invoice_number ?? '-'}</Row>
        <Row label="Razorpay payment id">
          <code className="font-mono text-xs">{payment.razorpay_payment_id}</code>
        </Row>
      </dl>

      <section>
        <h3 className="mb-2 font-display text-[15px] font-bold text-ink">Refunds</h3>
        {payment.refunds.length === 0 ? (
          <p className="text-sm text-muted">Nothing has been refunded.</p>
        ) : (
          <ul className="space-y-2.5">
            {payment.refunds.map((r) => (
              <RefundRow key={r.id} refund={r} />
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function RefundRow({ refund }: { refund: PaymentRefund }) {
  const status = refundStatus(refund.status);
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
      {refund.status === 'requested' ? (
        <p className="mt-1.5 text-xs font-medium text-warn">We keep checking with Razorpay. Please do not refund this in the Razorpay dashboard as well.</p>
      ) : null}
    </li>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium text-muted">{label}</dt>
      <dd className="mt-1 break-words text-ink">{children}</dd>
    </div>
  );
}
