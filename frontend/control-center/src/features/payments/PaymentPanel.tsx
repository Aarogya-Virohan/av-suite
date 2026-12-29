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
import type { PaymentDetail, PaymentRefund, RefundDecision } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';
import { useCheckWaitingRefund, useDecideRefund, usePayment, useStopAutoDebit } from './hooks';
import { NO_CLINIC, PAYMENT_STATUS_LABEL, PAYMENT_STATUS_TONE } from './labels';
import { decisionTexts, mustLookAgain } from './refund';
import { RefundForm } from './RefundForm';
import { RefundRow } from './RefundRow';

type Mode = 'detail' | 'refund' | 'stop' | 'decide';
interface Decision {
  action: RefundDecision;
  refundId: string;
}
interface Notice {
  text: string;
  tone: 'done' | 'look';
}

/** One payment: what happened, what was given back, and for an Owner the refund. */
export function PaymentPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const canManage = useCan('platform.payments.manage');
  const query = usePayment(id);
  const stop = useStopAutoDebit(id);
  const check = useCheckWaitingRefund(id);
  const decide = useDecideRefund(id);
  const [decision, setDecision] = useState<Decision | null>(null);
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
    check.reset();
    decide.reset();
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

  const deciding = mode === 'decide' ? payment?.refunds.find((r) => r.id === decision?.refundId) : undefined;
  if (payment && canManage && decision && deciding) {
    const { title, text } = decisionTexts(decision.action, deciding, payment);
    return (
      <ReasonActionSlideOver
        isOpen
        onClose={back}
        title={title}
        subtitle={`${name} · ${formatPaise(deciding.amount_paise)}`}
        description={text}
        confirmLabel={title}
        isPending={decide.isPending}
        serverError={decide.isError ? errorMessage(decide.error) : null}
        onConfirm={(reason) =>
          decide.mutate(
            { ...decision, reason },
            {
              onSuccess: (r) => show({ text: r.message, tone: r.refund_status === 'requested' ? 'look' : 'done' }),
              // The answer may be lost although the refund was sent: show the payment first.
              onError: (error) => {
                if (mustLookAgain(error)) show({ text: errorMessage(error), tone: 'look' });
              },
            },
          )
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
          <Detail
            payment={payment}
            refundRow={(refund) => (
              <RefundRow
                key={refund.id}
                refund={refund}
                decisionText={payment.attention.find((a) => a.code === 'refund_decision')?.text}
                canManage={canManage}
                busy={check.isPending || query.isFetching}
                checking={check.isPending && check.variables === refund.id}
                checked={check.variables === refund.id && !check.isPending ? (check.isError ? errorMessage(check.error) : check.data?.message) : undefined}
                onCheck={() => {
                  setNotice(null);
                  check.mutate(refund.id);
                }}
                onDecide={(action) => {
                  setDecision({ action, refundId: refund.id });
                  open('decide');
                }}
              />
            )}
          />
          {canManage && (payment.can_refund || payment.auto_debit_runs) ? (
            <div className="flex flex-wrap justify-end gap-2.5 border-t border-line pt-5">
              {payment.auto_debit_runs && payment.attention.some((a) => a.code === 'auto_debit_running') ? (
                <Button type="button" variant="secondary" onClick={() => open('stop')} disabled={check.isPending}>
                  Stop the auto-debit
                </Button>
              ) : null}
              {payment.can_refund ? (
                <Button type="button" onClick={() => open('refund')} disabled={query.isFetching || check.isPending}>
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

function Detail({ payment, refundRow }: { payment: PaymentDetail; refundRow: (refund: PaymentRefund) => React.ReactNode }) {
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
            {payment.refunds.map(refundRow)}
          </ul>
        )}
      </section>
    </>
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
