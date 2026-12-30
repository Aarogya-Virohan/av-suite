/*
 * Types of /platform/payments (docs/marketplace/PAYMENTS_ADMIN.md).
 * Money is whole paise. No phone, card or UPI data ever comes here.
 */
import type { PaginationParams } from './types';

export const PAYMENT_STATUSES = ['paid', 'partly_refunded', 'refunded', 'disputed', 'other'] as const;
export type PaymentStatus = (typeof PAYMENT_STATUSES)[number];

export interface PaymentListParams extends PaginationParams {
  /** Part of the clinic name. */
  clinic?: string;
  clinic_id?: string;
  status?: PaymentStatus;
  needs_attention?: boolean;
}

export interface PaymentAttention {
  code: string;
  /** Plain words from the server, shown as they are. */
  text: string;
}

export interface Payment {
  id: string;
  date: string;
  clinic_id: string | null;
  /** Null: the money arrived before a clinic existed. */
  clinic_name: string | null;
  plan_name: string | null;
  amount_paise: number;
  currency: string;
  status: PaymentStatus;
  invoice_number: string | null;
  refunded_paise: number;
  /** Asked for, but not finished at Razorpay. */
  open_refund_paise: number;
  left_paise: number;
  can_refund: boolean;
  razorpay_payment_id: string;
  attention: PaymentAttention[];
}

export interface PaymentRefund {
  id: string;
  created_at: string;
  amount_paise: number;
  /** requested, pending, processed, failed, or a new value from Razorpay. */
  status: string;
  reason: string;
  operator_name: string | null;
  razorpay_refund_id: string | null;
  processed_at: string | null;
  credit_note_number: string | null;
  /** The payment was also refunded in the Razorpay dashboard: an operator decides about this one. */
  needs_decision: boolean;
}

export interface PaymentDetail extends Payment {
  /** Masked. Only for a payment without a clinic. */
  email: string | null;
  tools: string[];
  paid_until: string | null;
  auto_debit_runs: boolean;
  refunds: PaymentRefund[];
}

export interface RefundRequest {
  /** Left out: everything that is left. */
  amount_paise?: number;
  /** left_paise as shown to the operator. Another refund in between makes the server refuse. */
  expected_left_paise: number;
  reason: string;
  stop_subscription?: boolean;
  close_tools?: boolean;
}

export type AutoDebitState = 'stopped' | 'already_stopped' | 'still_running' | 'none' | 'not_asked';

export interface RefundResult {
  refund_id: string;
  refund_status: string;
  amount_paise: number;
  auto_debit: AutoDebitState;
  tools: {
    state: 'closed' | 'nothing_to_close' | 'waiting' | 'not_closed' | 'not_asked';
    closed: string[];
    left_open: { name: string; why: 'other_subscription' | 'given_by_support' }[];
  };
  /** The whole result in plain words. */
  message: string;
}

/** send: pay it in addition. drop: do not send it any more. */
export type RefundDecision = 'send' | 'drop';

export interface DecideRefundRequest {
  action: RefundDecision;
  reason: string;
}

/** Where a waiting refund stands after "check" or "decide". */
export interface RefundState {
  refund_status: string;
  needs_decision: boolean;
  message: string;
}

export interface StopAutoDebitResult {
  auto_debit: AutoDebitState;
  message: string;
}
