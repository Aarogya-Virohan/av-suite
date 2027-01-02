import type { BadgeTone } from '@/components/ui/brand';
import type { PaymentStatus } from '@/lib/platform-api/types';

export const PAYMENT_STATUS_LABEL: Record<PaymentStatus, string> = {
  paid: 'Paid',
  partly_refunded: 'Partly refunded',
  refunded: 'Refunded',
  disputed: 'Disputed',
  other: 'Not received',
};
export const PAYMENT_STATUS_TONE: Record<PaymentStatus, BadgeTone> = {
  paid: 'ok',
  partly_refunded: 'info',
  refunded: 'neutral',
  disputed: 'warn',
  other: 'neutral',
};

const REFUND_STATUS: Record<string, { label: string; tone: BadgeTone }> = {
  requested: { label: 'Waiting for Razorpay', tone: 'warn' },
  processed: { label: 'Done', tone: 'ok' },
  failed: { label: 'Did not go through', tone: 'danger' },
};
/** Razorpay may add a status: everything unknown is still on its way. */
export const refundStatus = (status: string) => REFUND_STATUS[status] ?? { label: 'In progress', tone: 'info' as BadgeTone };

export const NO_CLINIC = 'No clinic yet';
