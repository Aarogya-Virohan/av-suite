/*
 * Example payments for the mock adapter: one of every case the page shows.
 * All clinics, ids, prices and addresses are invented (mock-store-seed style).
 */
import type { PaymentDetail, PaymentRefund } from '../types';
import { mockId, type SeedClinic } from './seed';

export interface MockPayment extends Omit<PaymentDetail, 'left_paise' | 'can_refund' | 'refunded_paise' | 'open_refund_paise' | 'status' | 'refunds'> {
  /** needs_decision is worked out when the payment is read, as on the server. */
  refunds: Omit<PaymentRefund, 'needs_decision'>[];
  /** What Razorpay says about the payment itself. */
  raw_status: 'captured' | 'refunded' | 'disputed';
  /** Demo: the first try to stop the auto-debit does not work. */
  stop_fails_once?: boolean;
}

const DAY = 86_400_000;
export const DASHBOARD_REASON = 'Refunded in the Razorpay dashboard';

export function buildPaymentSeed(now: Date, clinics: SeedClinic[]): MockPayment[] {
  const at = (daysAgo: number) => new Date(now.getTime() - daysAgo * DAY).toISOString();
  let invoice = 41;

  const make = (label: string, clinic: number | null, daysAgo: number, plan: string, tools: string[], rupees: number, extra: Partial<MockPayment> = {}): MockPayment => {
    const owner = clinic === null ? null : clinics[clinic % clinics.length];
    return {
      id: mockId(`payment:${label}`),
      date: at(daysAgo),
      clinic_id: owner?.id ?? null,
      clinic_name: owner?.name ?? null,
      plan_name: plan,
      amount_paise: rupees * 100,
      currency: 'INR',
      raw_status: 'captured',
      invoice_number: owner ? `AVS-2627-${String((invoice -= 1)).padStart(6, '0')}` : null,
      razorpay_payment_id: `pay_Mock${mockId(label).replace(/-/g, '').slice(0, 10)}`,
      attention: [],
      email: null,
      tools,
      paid_until: owner ? at(daysAgo - 30) : null,
      auto_debit_runs: true,
      refunds: [],
      ...extra,
    };
  };
  const refund = (label: string, daysAgo: number, rupees: number, status: string, extra: Partial<MockPayment['refunds'][number]> = {}) => ({
    id: mockId(`refund:${label}`),
    created_at: at(daysAgo),
    amount_paise: rupees * 100,
    status,
    reason: 'The clinic asked for it by phone.',
    operator_name: 'Onkar Dureja',
    razorpay_refund_id: status === 'requested' ? null : `rfnd_Mock${mockId(label).replace(/-/g, '').slice(0, 10)}`,
    processed_at: status === 'processed' ? at(daysAgo) : null,
    credit_note_number: null,
    ...extra,
  });

  return [
    make('paid-1', 0, 0.1, 'Posture Analysis (monthly)', ['Posture Tool'], 1180),
    make('taken', null, 0.6, 'CRM, Exercise Library (monthly)', ['CRM', 'Exercise Library', 'Exercise Prescription'], 4130, {
      email: 'a***@example.com',
      attention: [{ code: 'not_opened', text: 'The clinic was not created: this email already has an AV Suite account.' }],
    }),
    make('paid-2', 2, 1, 'Exercise Library (monthly)', ['Exercise Library', 'Exercise Prescription'], 1770, { stop_fails_once: true }),
    make('after-replacement', 3, 2, 'Posture Analysis (monthly)', ['Posture Tool'], 1180, {
      auto_debit_runs: false,
      attention: [
        { code: 'charged_after_replacement', text: 'This was charged for an old subscription after the clinic had bought a new one. Please refund it.' },
      ],
    }),
    make('open', 5, 4, 'CRM (monthly)', ['CRM'], 2360, {
      refunds: [refund('open', 2, 1000, 'requested')],
      attention: [{ code: 'refund_open', text: 'A refund has been open for more than a day.' }],
    }),
    make('decision', 6, 5, 'Posture Analysis (monthly)', ['Posture Tool'], 1180, {
      refunds: [
        refund('decision-dashboard', 1, 500, 'processed', { reason: DASHBOARD_REASON, operator_name: null, credit_note_number: 'AVC-2627-000003' }),
        refund('decision', 1.1, 500, 'requested'),
      ],
    }),
    make('partly', 8, 9, 'Psychosocial Screening, Posture Analysis (monthly)', ['Posture Tool', 'Psycho-social Screening'], 2124, {
      refunds: [refund('partly', 6, 500, 'processed', { credit_note_number: 'AVC-2627-000002' })],
    }),
    make('disputed', 11, 12, 'CRM (monthly)', ['CRM'], 2360, {
      raw_status: 'disputed',
      attention: [{ code: 'disputed', text: 'The payer has disputed this payment with their bank.' }],
    }),
    make('dashboard', 14, 15, 'Exercise Library (monthly)', ['Exercise Library', 'Exercise Prescription'], 1770, {
      raw_status: 'refunded',
      refunds: [refund('dashboard', 13, 1770, 'processed', { reason: DASHBOARD_REASON, operator_name: null, credit_note_number: 'AVC-2627-000001' })],
      attention: [{ code: 'auto_debit_running', text: 'The money was given back, but the auto-debit still runs.' }],
    }),
    ...Array.from({ length: 6 }, (_, i) => make(`older-${i}`, 17 + i * 3, 20 + i * 3, 'CRM, Posture Analysis (monthly)', ['CRM', 'Posture Tool'], 3540)),
  ];
}
