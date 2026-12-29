/* In-memory /platform/payments, after docs/marketplace/PAYMENTS_ADMIN.md. */
import type { PlatformPermission } from '../../platform-rbac';
import type { PaymentsApi } from '../api';
import { PlatformApiError } from '../errors';
import type { AutoDebitState, ItemResponse, PageResponse, PaginationParams, Payment, PaymentDetail, RefundResult, RefundState } from '../types';
import { buildPaymentSeed, DASHBOARD_REASON, type MockPayment } from './payments-seed';
import type { SeedClinic, SeedOperator } from './seed';

interface Tools {
  auth: (permission: PlatformPermission) => SeedOperator;
  now: () => Date;
  newId: (kind: string) => string;
  page: <T>(rows: T[], params: PaginationParams) => PageResponse<T>;
  requireReason: (reason: unknown) => string;
  audit: (operator: SeedOperator, action: string, payment: MockPayment, reason: string, details: Record<string, unknown>) => void;
}

const item = <T>(data: T) => ({ data, meta: null }) as unknown as ItemResponse<T>;
const refuse = (status: number, code: string, message: string, field?: string): never => {
  throw new PlatformApiError(status, { code, message, field: field ?? null });
};
const STOP_TEXT: Partial<Record<AutoDebitState, string>> = {
  stopped: 'The auto-debit is stopped.',
  already_stopped: 'The auto-debit had already stopped.',
  still_running: 'The auto-debit still runs. Please try to stop it again.',
};

const DECISION_TEXT = 'A refund was made in the Razorpay dashboard while one here was still waiting. Please decide whether the waiting one is still needed.';
const IN_FLIGHT_MS = 2 * 60_000;
type MockRefund = MockPayment['refunds'][number];

const isFinal = (refund: MockRefund) => refund.status === 'processed' || refund.status === 'failed';

/** Ours waits, and somebody refunded the same payment in the Razorpay dashboard. */
function needsDecision(row: MockPayment, refund: MockRefund): boolean {
  const alive = row.refunds.filter((r) => r.status !== 'failed');
  return (
    refund.status === 'requested' &&
    refund.razorpay_refund_id === null &&
    alive.some((r) => r.razorpay_refund_id !== null && r.reason === DASHBOARD_REASON) &&
    alive.reduce((n, r) => n + r.amount_paise, 0) <= row.amount_paise
  );
}

function detail(row: MockPayment): PaymentDetail {
  const { raw_status, stop_fails_once: _demo, ...rest } = row;
  void _demo;
  const sum = (want: (status: string) => boolean) => row.refunds.filter((r) => want(r.status)).reduce((n, r) => n + r.amount_paise, 0);
  const refunded = sum((s) => s === 'processed');
  const open = sum((s) => s !== 'processed' && s !== 'failed');
  const left = Math.max(0, row.amount_paise - refunded - open);
  const status = refunded >= row.amount_paise ? 'refunded' : raw_status === 'disputed' ? 'disputed' : refunded > 0 ? 'partly_refunded' : 'paid';
  const refunds = row.refunds.map((r) => ({ ...r, needs_decision: needsDecision(row, r) }));
  const attention = refunds.some((r) => r.needs_decision)
    ? [...row.attention.filter((a) => a.code !== 'refund_open'), { code: 'refund_decision', text: DECISION_TEXT }]
    : row.attention;
  return { ...rest, refunds, attention, status, refunded_paise: refunded, open_refund_paise: open, left_paise: left, can_refund: raw_status === 'captured' && left > 0 };
}

function listed(row: MockPayment): Payment {
  const { email: _e, tools: _t, paid_until: _p, auto_debit_runs: _a, refunds: _r, ...rest } = detail(row);
  void [_e, _t, _p, _a, _r];
  return rest;
}

export class MockPayments {
  readonly rows: MockPayment[];

  constructor(now: Date, clinics: SeedClinic[], rows?: MockPayment[] | null) {
    this.rows = rows ?? buildPaymentSeed(now, clinics);
  }

  api({ auth, now, newId, page, requireReason, audit }: Tools): PaymentsApi {
    const find = (id: string) => this.rows.find((r) => r.id === id) ?? refuse(404, 'NOT_FOUND', 'This payment could not be found.');
    const without = (row: MockPayment, ...codes: string[]) => row.attention.filter((a) => !codes.includes(a.code));

    const stop = (operator: SeedOperator, row: MockPayment, reason: string): AutoDebitState => {
      if (!row.auto_debit_runs) return 'already_stopped';
      if (row.stop_fails_once) {
        row.stop_fails_once = false;
        row.attention = [...row.attention, { code: 'auto_debit_running', text: 'The money was given back, but the auto-debit still runs.' }];
        audit(operator, 'payment.auto_debit_still_running', row, reason, {});
        return 'still_running';
      }
      row.auto_debit_runs = false;
      row.attention = without(row, 'auto_debit_running');
      audit(operator, 'payment.auto_debit_stopped', row, reason, {});
      return 'stopped';
    };

    const findRefund = (row: MockPayment, refundId: string) =>
      row.refunds.find((r) => r.id === refundId) ?? refuse(404, 'NOT_FOUND', 'This refund could not be found.');
    const mayRun = (refund: MockRefund) => now().getTime() - Date.parse(refund.created_at) < IN_FLIGHT_MS;
    const creditNote = (row: MockPayment) => {
      const notes = this.rows.flatMap((r) => r.refunds).filter((r) => r.credit_note_number).length;
      return row.invoice_number ? `AVC-2627-${String(notes + 1).padStart(6, '0')}` : null;
    };
    /** Razorpay takes every refund of the mock at once. */
    const sendAgain = (operator: SeedOperator, row: MockPayment, refund: MockRefund, reason: string) => {
      const details = { refund_id: refund.id, amount_paise: refund.amount_paise };
      audit(operator, 'payment.refund_send_again', row, reason, details);
      Object.assign(refund, {
        status: 'processed',
        razorpay_refund_id: `rfnd_Mock${refund.id.replace(/-/g, '').slice(0, 10)}`,
        processed_at: now().toISOString(),
        credit_note_number: creditNote(row),
      });
      row.attention = without(row, 'refund_open');
      audit(operator, 'payment.refund_processed', row, refund.reason, details);
      if (detail(row).left_paise === 0) row.raw_status = 'refunded';
    };
    const state = (row: MockPayment, refund: MockRefund, message: string) =>
      item<RefundState>({ refund_status: refund.status, needs_decision: needsDecision(row, refund), message });

    return {
      listPayments: async (params) => {
        auth('platform.payments.read');
        const clinic = params.clinic?.trim().toLowerCase();
        const rows = this.rows
          .map(listed)
          .filter((p) => !clinic || p.clinic_name?.toLowerCase().includes(clinic))
          .filter((p) => !params.clinic_id || p.clinic_id === params.clinic_id)
          .filter((p) => !params.status || p.status === params.status)
          .filter((p) => !params.needs_attention || p.attention.length > 0)
          .sort((a, b) => b.date.localeCompare(a.date));
        return page(rows, params);
      },
      getPayment: async (id) => {
        auth('platform.payments.read');
        return item(detail(find(id)));
      },
      refundPayment: async (id, body) => {
        const operator = auth('platform.payments.manage');
        const reason = requireReason(body.reason);
        const row = find(id);
        const { can_refund, left_paise: left } = detail(row);
        if (row.raw_status !== 'captured') refuse(409, 'NOT_REFUNDABLE', 'Only a payment that was received, and is not refunded or disputed, can be refunded.');
        if (body.expected_left_paise !== left) {
          refuse(409, 'REFUND_CHANGED', 'Another refund of this payment was made in the meantime. Please check the payment again before you refund more.');
        }
        const amount = body.amount_paise ?? left;
        if (!Number.isInteger(amount) || amount < 100) refuse(422, 'VALIDATION_ERROR', 'amount_paise is out of range.', 'amount_paise');
        if (!can_refund || amount > left) refuse(409, 'REFUND_TOO_HIGH', 'This is more than what is left of the payment.');

        const full = amount === left;
        const at = now().toISOString();
        const refundId = newId('refund');
        row.refunds = [
          {
            id: refundId, created_at: at, amount_paise: amount, status: 'processed', reason, operator_name: operator.name,
            razorpay_refund_id: `rfnd_Mock${refundId.replace(/-/g, '').slice(0, 10)}`, processed_at: at,
            credit_note_number: creditNote(row),
          },
          ...row.refunds,
        ];
        row.attention = without(row, 'refund_failed', 'charged_after_replacement', ...(full ? ['not_opened', 'amount_mismatch'] : []));
        audit(operator, 'payment.refund_requested', row, reason, { amount_paise: amount });
        audit(operator, 'payment.refund_processed', row, reason, { amount_paise: amount });
        const autoDebit = (body.stop_subscription ?? full) ? stop(operator, row, reason) : 'not_asked';
        if (detail(row).left_paise === 0) row.raw_status = 'refunded';

        const closed = body.close_tools && row.clinic_id ? row.tools : [];
        if (closed.length > 0) audit(operator, 'payment.tools_closed', row, reason, { closed });
        const toolsState: RefundResult['tools']['state'] = !body.close_tools ? 'not_asked' : closed.length > 0 ? 'closed' : 'nothing_to_close';
        return item<RefundResult>({
          refund_id: refundId,
          refund_status: 'processed',
          amount_paise: amount,
          auto_debit: autoDebit,
          tools: { state: toolsState, closed, left_open: [] },
          message: ['The refund is done.', STOP_TEXT[autoDebit], closed.length > 0 ? `Closed now: ${closed.join(', ')}.` : null].filter(Boolean).join(' '),
        });
      },
      checkWaitingRefund: async (id, refundId) => {
        const operator = auth('platform.payments.manage');
        const row = find(id);
        const refund = findRefund(row, refundId);
        if (needsDecision(row, refund)) return state(row, refund, DECISION_TEXT);
        if (refund.status === 'requested' && !mayRun(refund)) sendAgain(operator, row, refund, '');
        if (refund.status === 'processed') return state(row, refund, 'The refund is done.');
        if (isFinal(refund)) return state(row, refund, 'This refund is closed, and no money was sent for it.');
        return state(row, refund, 'Razorpay has not confirmed the refund yet. The amount is reserved and we keep checking.');
      },
      decideRefund: async (id, refundId, body) => {
        const operator = auth('platform.payments.manage');
        const reason = requireReason(body.reason);
        if (body.action !== 'send' && body.action !== 'drop') refuse(422, 'VALIDATION_ERROR', 'action must be send or drop.', 'action');
        const row = find(id);
        const refund = findRefund(row, refundId);
        if (!needsDecision(row, refund)) {
          const text = refund.status === 'processed' ? 'It is done.' : isFinal(refund) ? 'It is closed, and no money was sent for it.' : 'It is still waiting for Razorpay.';
          refuse(409, 'REFUND_DECIDED', `This refund no longer needs a decision. ${text}`);
        }
        if (mayRun(refund)) refuse(409, 'REFUND_STILL_RUNNING', 'This refund was sent a moment ago and may still go through. Please try again in two minutes.');
        if (body.action === 'send') {
          sendAgain(operator, row, refund, reason);
          return state(row, refund, 'The refund is done.');
        }
        refund.status = 'failed';
        row.attention = without(row, 'refund_open');
        audit(operator, 'payment.refund_failed', row, refund.reason, { refund_id: refund.id, amount_paise: refund.amount_paise });
        audit(operator, 'payment.refund_dropped', row, reason, { refund_id: refund.id, amount_paise: refund.amount_paise });
        return state(row, refund, 'This refund will not be sent. The amount can be refunded again.');
      },
      stopAutoDebit: async (id, body) => {
        const operator = auth('platform.payments.manage');
        const reason = requireReason(body.reason);
        const state = stop(operator, find(id), reason);
        return item({ auto_debit: state, message: STOP_TEXT[state] ?? '' });
      },
    };
  }
}
