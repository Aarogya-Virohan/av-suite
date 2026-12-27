import { describe, expect, it } from 'vitest';
import { PlatformApiError } from '@/lib/platform-api/errors';
import type { PaymentDetail } from '@/lib/platform-api/types';
import { refundStatus } from './labels';
import { checkRefund, confirmTexts, mustLookAgain, refundForm, willStop } from './refund';

const PAYMENT: PaymentDetail = {
  id: 'p1', date: '2026-12-20T10:00:00Z', clinic_id: 'c1', clinic_name: 'Aarohan Physio', plan_name: 'Posture (monthly)', amount_paise: 118000, currency: 'INR',
  status: 'partly_refunded', invoice_number: 'AVS-2627-000001', refunded_paise: 18000, open_refund_paise: 0, left_paise: 100000, can_refund: true,
  razorpay_payment_id: 'pay_1', attention: [], email: null, tools: ['Posture Tool'], paid_until: null, auto_debit_runs: true, refunds: [],
};

describe('refund form', () => {
  it('starts with all that is left and stops the auto-debit for a full refund only', () => {
    const form = refundForm(PAYMENT);
    expect(form.amount).toBe('1000.00');
    expect(willStop(form, PAYMENT)).toBe(true);
    expect(willStop({ ...form, amount: '999.99' }, PAYMENT)).toBe(false);
    expect(willStop({ ...form, stop: false }, PAYMENT)).toBe(false);
    expect(willStop({ ...form, amount: '10', stop: true }, PAYMENT)).toBe(true);
    expect(willStop(form, { ...PAYMENT, auto_debit_runs: false })).toBe(false);
  });

  it('sends whole paise and the amount the operator saw', () => {
    expect(checkRefund({ amount: '1,000', reason: ' Asked by phone ', stop: null, close: true }, PAYMENT)).toEqual({
      ok: true,
      body: { amount_paise: 100000, expected_left_paise: 100000, reason: 'Asked by phone', stop_subscription: true, close_tools: true },
    });
    expect(checkRefund({ amount: '5', reason: 'x', stop: null, close: true }, { ...PAYMENT, clinic_id: null })).toMatchObject({ body: { close_tools: false } });
  });

  it.each(['', '0', '0.99', '1000.01', '-5', '1.234', 'abc'])('refuses the amount %j', (amount) => {
    expect(checkRefund({ amount, reason: 'x', stop: null, close: false }, PAYMENT)).toMatchObject({ ok: false, errors: { amount: expect.any(String) } });
  });

  it('needs a reason', () => {
    expect(checkRefund({ ...refundForm(PAYMENT), reason: '  ' }, PAYMENT)).toMatchObject({ ok: false, errors: { reason: expect.any(String) } });
  });

  it('asks again with clinic, amount and what happens', () => {
    const body = { amount_paise: 50000, expected_left_paise: 100000, reason: 'x', stop_subscription: false, close_tools: true };
    const { title, text } = confirmTexts(body, PAYMENT);
    expect(title).toBe('Refund ₹500.00 to Aarohan Physio?');
    expect(text).toContain('The auto-debit goes on.');
    expect(text).toContain('loses access at once to: Posture Tool');
    expect(confirmTexts(body, { ...PAYMENT, clinic_name: null }).title).toContain('no clinic yet');
  });

  it('sends the operator back to the payment when a refund may exist already', () => {
    const error = (status: number, code: string) => new PlatformApiError(status, { code, message: 'x' });
    expect(mustLookAgain(error(0, 'NETWORK_ERROR'))).toBe(true);
    expect(mustLookAgain(error(409, 'REFUND_CHANGED'))).toBe(true);
    expect(mustLookAgain(error(500, 'INTERNAL_ERROR'))).toBe(true);
    expect(mustLookAgain(new Error('x'))).toBe(true);
    expect(mustLookAgain(error(422, 'VALIDATION_ERROR'))).toBe(false);
    expect(mustLookAgain(error(503, 'PAYMENTS_NOT_AVAILABLE'))).toBe(false);
  });

  it('shows an unknown refund status as on its way', () => {
    expect(refundStatus('pending').label).toBe('In progress');
    expect(refundStatus('something_new').label).toBe('In progress');
    expect(refundStatus('failed').tone).toBe('danger');
  });
});
