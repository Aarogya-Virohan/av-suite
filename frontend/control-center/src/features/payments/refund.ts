import { formatPaise, paiseToRupees, rupeesToPaise } from '@/features/marketplace/money';
import { REASON_MAX } from '@/components/forms/reason';
import { isPlatformApiError } from '@/lib/platform-api/errors';
import type { PaymentDetail, PaymentRefund, RefundDecision, RefundRequest } from '@/lib/platform-api/types';
import { NO_CLINIC } from './labels';

export interface RefundForm {
  amount: string;
  reason: string;
  /** Null: not touched, so it follows the amount. */
  stop: boolean | null;
  close: boolean;
}

export const MIN_REFUND_PAISE = 100;

export const refundForm = (payment: PaymentDetail): RefundForm => ({ amount: paiseToRupees(payment.left_paise), reason: '', stop: null, close: false });

/** A full refund stops the auto-debit unless the operator says otherwise. */
export const willStop = (form: RefundForm, payment: PaymentDetail): boolean =>
  payment.auto_debit_runs && (form.stop ?? rupeesToPaise(form.amount) === payment.left_paise);

export const canClose = (payment: PaymentDetail): boolean => payment.clinic_id !== null && payment.tools.length > 0;

export type RefundCheck = { ok: true; body: RefundRequest } | { ok: false; errors: { amount?: string; reason?: string } };

export function checkRefund(form: RefundForm, payment: PaymentDetail): RefundCheck {
  const errors: { amount?: string; reason?: string } = {};
  const paise = rupeesToPaise(form.amount);
  const reason = form.reason.trim();
  if (paise === null) errors.amount = 'Enter an amount in rupees, for example 500 or 499.50.';
  else if (paise < MIN_REFUND_PAISE) errors.amount = 'The smallest refund is ₹1.';
  else if (paise > payment.left_paise) errors.amount = `At most ${formatPaise(payment.left_paise)} is left to refund.`;
  if (!reason) errors.reason = 'A reason is required. It is saved in the audit log.';
  else if (reason.length > REASON_MAX) errors.reason = `Keep the reason under ${REASON_MAX} characters.`;
  if (paise === null || errors.amount || errors.reason) return { ok: false, errors };
  return {
    ok: true,
    body: {
      amount_paise: paise,
      expected_left_paise: payment.left_paise,
      reason,
      stop_subscription: willStop(form, payment),
      close_tools: form.close && canClose(payment),
    },
  };
}

/** The question asked once more before money moves. */
export function confirmTexts(body: RefundRequest, payment: PaymentDetail): { title: string; text: string } {
  const amount = formatPaise(body.amount_paise ?? payment.left_paise);
  const effects = [
    'The money goes back the way it was paid. This cannot be undone.',
    body.stop_subscription ? 'The auto-debit stops.' : payment.auto_debit_runs ? 'The auto-debit goes on.' : null,
    body.close_tools ? `The clinic loses access at once to: ${payment.tools.join(', ')}.` : null,
  ];
  return { title: `Refund ${amount} to ${payment.clinic_name ?? NO_CLINIC.toLowerCase()}?`, text: effects.filter(Boolean).join(' ') };
}

/** What each decision about a waiting refund does, said before it is made. */
export function decisionTexts(action: RefundDecision, refund: PaymentRefund, payment: PaymentDetail): { title: string; text: string } {
  if (action === 'drop') {
    return {
      title: 'Do not send it',
      text: 'No more money is sent for this request. The auto-debit and the tools stay as they are now.',
    };
  }
  const amount = formatPaise(refund.amount_paise);
  return {
    title: 'Send it as well',
    text: `${amount} goes to ${payment.clinic_name ?? NO_CLINIC.toLowerCase()}. This money is paid in addition to the refund made in the Razorpay dashboard. It cannot be undone.`,
  };
}

/**
 * After these the form must not be sent again as it is: a refund may already
 * exist (answer lost, or made by someone else). The operator sees the payment
 * with its refunds first.
 */
export function mustLookAgain(error: unknown): boolean {
  if (!isPlatformApiError(error)) return true;
  return error.status !== 422 && error.status !== 403 && error.code !== 'PAYMENTS_NOT_AVAILABLE';
}
