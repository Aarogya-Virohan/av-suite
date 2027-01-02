'use client';

import React, { useId, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { textareaClass } from '@/components/forms/ReasonActionSlideOver';
import { REASON_MAX } from '@/components/forms/reason';
import { Button, FieldLabel, inputClass } from '@/components/ui/brand';
import { ConfirmDialog } from '@/features/marketplace/ConfirmDialog';
import { CheckField, FieldMessage } from '@/features/marketplace/fields';
import { formatPaise } from '@/features/marketplace/money';
import { cn } from '@/lib/cn';
import { errorMessage } from '@/lib/platform-api/errors';
import type { PaymentDetail, RefundRequest, RefundResult } from '@/lib/platform-api/types';
import { useRefund } from './hooks';
import { canClose, checkRefund, confirmTexts, mustLookAgain, refundForm, willStop } from './refund';

/**
 * Keeps the payment as it was when the form was opened. The server compares
 * that amount with what is left now, so a second click never refunds twice.
 */
export function RefundForm({
  payment: current,
  onPendingChange,
  onDone,
  onLookAgain,
  onCancel,
}: {
  payment: PaymentDetail;
  onPendingChange: (pending: boolean) => void;
  onDone: (result: RefundResult) => void;
  onLookAgain: (message: string) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [payment] = useState(current);
  const [form, setForm] = useState(() => refundForm(payment));
  const [errors, setErrors] = useState<{ amount?: string; reason?: string }>({});
  const [message, setMessage] = useState<string | null>(null);
  const [asking, setAsking] = useState<RefundRequest | null>(null);
  const refund = useRefund(payment.id);
  const stops = willStop(form, payment);

  const update = (changes: Partial<typeof form>) => {
    setForm((old) => ({ ...old, ...changes }));
    setErrors({});
    setMessage(null);
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const checked = checkRefund(form, payment);
    if (checked.ok) setAsking(checked.body);
    else setErrors(checked.errors);
  };

  const send = async (body: RefundRequest) => {
    onPendingChange(true);
    try {
      onDone(await refund.mutateAsync(body));
    } catch (error) {
      setAsking(null);
      const text = errorMessage(error, 'The answer was lost. Please check the refunds below before you try again.');
      if (mustLookAgain(error)) onLookAgain(text);
      else setMessage(text);
    } finally {
      onPendingChange(false);
    }
  };

  const question = asking ? confirmTexts(asking, payment) : null;
  return (
    <form onSubmit={submit} className="space-y-5" noValidate>
      <div>
        <FieldLabel htmlFor={`${id}-amount`}>Amount in rupees</FieldLabel>
        <input
          id={`${id}-amount`}
          inputMode="decimal"
          value={form.amount}
          aria-invalid={!!errors.amount}
          aria-describedby={`${id}-amount-text`}
          onChange={(e) => update({ amount: e.target.value })}
          className={cn(inputClass, 'tabular-nums', errors.amount && 'border-danger')}
        />
        <FieldMessage id={`${id}-amount-text`} error={errors.amount} hint={`${formatPaise(payment.left_paise)} of ${formatPaise(payment.amount_paise)} is left to refund.`} />
      </div>

      <div>
        <FieldLabel htmlFor={`${id}-reason`}>Reason (required)</FieldLabel>
        <textarea
          id={`${id}-reason`}
          rows={3}
          maxLength={REASON_MAX}
          value={form.reason}
          placeholder="Why is this money given back? This is saved in the audit log and is not sent to Razorpay."
          aria-invalid={!!errors.reason}
          aria-describedby={`${id}-reason-text`}
          onChange={(e) => update({ reason: e.target.value })}
          className={cn(textareaClass, errors.reason && 'border-danger')}
        />
        <FieldMessage id={`${id}-reason-text`} error={errors.reason} />
      </div>

      <div className="space-y-4 rounded-xl border border-line bg-canvas p-4">
        {payment.auto_debit_runs ? (
          <CheckField
            label="Stop the auto-debit"
            hint={
              payment.clinic_id
                ? 'Razorpay takes no more money from this clinic for this plan. The tools stay open until the end of the paid period.'
                : 'Razorpay takes no more money for this plan.'
            }
            checked={stops}
            onChange={(stop) => update({ stop })}
          />
        ) : (
          <p className="text-sm text-ink-2">The auto-debit has already stopped.</p>
        )}
        {canClose(payment) ? (
          <CheckField
            label="Close the tools now: the clinic loses access at once"
            hint={`${payment.tools.join(', ')}. Tools paid in another plan, or opened by AV support, stay open. No clinic data is deleted.`}
            checked={form.close}
            onChange={(close) => update({ close })}
          />
        ) : null}
        {form.close && payment.auto_debit_runs && !stops ? (
          <p role="status" className="text-xs font-medium text-warn">
            The clinic would go on paying for closed tools. Please stop the auto-debit too.
          </p>
        ) : null}
      </div>

      {message ? (
        <p role="alert" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
          {message}
        </p>
      ) : null}

      <div className="flex justify-end gap-2.5 border-t border-line pt-5">
        <Button type="button" variant="secondary" onClick={onCancel} disabled={refund.isPending}>
          Back
        </Button>
        <Button type="submit" disabled={refund.isPending}>
          {refund.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Refund
        </Button>
      </div>

      {asking && question ? (
        <ConfirmDialog
          title={question.title}
          text={question.text}
          confirmLabel="Yes, refund"
          cancelLabel="Go back"
          pending={refund.isPending}
          onConfirm={() => send(asking)}
          onCancel={() => setAsking(null)}
        />
      ) : null}
    </form>
  );
}
