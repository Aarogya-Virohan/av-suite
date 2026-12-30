import type { BadgeTone } from '../../components/ui/brand';
import type { InvoiceStatus } from '../../types/api';

/**
 * One word per invoice state on every billing screen (LIVE-D24). The values in
 * the API stay: a new invoice is "issued", one whose payment was voided is
 * "unpaid", and both mean the same to the clinic.
 */
const INVOICE_STATUS_LABEL: Record<InvoiceStatus, string> = {
  draft: 'Draft',
  issued: 'Unpaid',
  unpaid: 'Unpaid',
  overdue: 'Overdue',
  partial: 'Partly paid',
  paid: 'Paid',
  cancelled: 'Cancelled',
};

export const invoiceStatusLabel = (status: string) => INVOICE_STATUS_LABEL[status as InvoiceStatus] ?? status;

/** One colour per word: both stored values of "Unpaid" are blue, only overdue is red. */
const INVOICE_STATUS_TONE: Record<InvoiceStatus, BadgeTone> = {
  draft: 'neutral',
  issued: 'info',
  unpaid: 'info',
  overdue: 'danger',
  partial: 'warn',
  paid: 'ok',
  cancelled: 'neutral',
};

export const invoiceStatusTone = (status: string): BadgeTone => INVOICE_STATUS_TONE[status as InvoiceStatus] ?? 'neutral';

/** The status filter as the API takes it: "Unpaid" on the screen covers both stored values. */
export function invoiceStatusQuery(status: string | undefined): { status?: string; also_status?: string } {
  return status === 'unpaid' || status === 'issued' ? { status: 'unpaid', also_status: 'issued' } : { status };
}

/** There is money on it, so there is a receipt to show (a free invoice is paid without one). */
export const hasReceipt = (inv: { status: string; paid_amount: number | string }) =>
  (inv.status === 'paid' || inv.status === 'partial') && Number(inv.paid_amount || 0) > 0;

const INDIA = 'Asia/Kolkata';
const dayFormat = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: INDIA });
const timeFormat = new Intl.DateTimeFormat('en-US', { hour: '2-digit', minute: '2-digit', hour12: true, timeZone: INDIA });

/** "30 Dec 2026", the day in India whatever zone the device is set to. */
export function formatDay(value: string | null | undefined): string | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : dayFormat.format(date);
}

/** "30 Dec 2026, 06:00 PM" in India time. */
export function formatDayTime(value: string | null | undefined): string {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : `${dayFormat.format(date)}, ${timeFormat.format(date)}`;
}
