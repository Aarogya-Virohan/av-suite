import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as platform from '@/lib/platform-api';
import type { PlatformApi } from '@/lib/platform-api/api';
import { PlatformApiError } from '@/lib/platform-api/errors';
import type { PaymentDetail, PaymentRefund } from '@/lib/platform-api/types';
import { useCheckWaitingRefund, useDecideRefund } from './hooks';
import { decisionTexts } from './refund';
import { RefundRow } from './RefundRow';

const SENTENCE = 'A refund was made in the Razorpay dashboard while one here was still waiting. Please decide whether the waiting one is still needed.';
const REFUND: PaymentRefund = {
  id: 'r1', created_at: '2026-12-20T10:00:00Z', amount_paise: 50000, status: 'requested', reason: 'Asked by phone', operator_name: 'Owner',
  razorpay_refund_id: null, processed_at: null, credit_note_number: null, needs_decision: false,
};
const noop = () => undefined;

function row(refund: Partial<PaymentRefund>, more: { canManage?: boolean; busy?: boolean; checked?: string } = {}) {
  const html = renderToStaticMarkup(
    <ul>
      <RefundRow refund={{ ...REFUND, ...refund }} decisionText={SENTENCE} canManage busy={false} checking={false} onCheck={noop} onDecide={noop} {...more} />
    </ul>,
  );
  const buttons = [...html.matchAll(/<button([^>]*)>(.*?)<\/button>/g)];
  return { html, labels: buttons.map((b) => b[2].replace(/<[^>]*>/g, '')), disabled: buttons.map((b) => / disabled=/.test(b[1])) };
}

describe('a refund in the payment panel', () => {
  it.each([
    ['requested', false, ['Check again']],
    ['pending', false, ['Check again']],
    ['something_new', false, ['Check again']],
    ['requested', true, ['Send it as well', 'Do not send it']],
    ['processed', false, []],
    ['failed', false, []],
  ])('%s, needs a decision: %s', (status, needs_decision, labels) => {
    expect(row({ status, needs_decision }).labels).toEqual(labels);
    expect(row({ status, needs_decision }, { canManage: false }).labels).toEqual([]);
  });

  it('says why a decision is needed, to Support too', () => {
    for (const canManage of [true, false]) {
      expect(row({ needs_decision: true }, { canManage }).html).toContain(SENTENCE);
      expect(row({}, { canManage }).html).not.toContain(SENTENCE);
    }
  });

  it('disables the buttons while a request runs and shows what a check said', () => {
    expect(row({ needs_decision: true }, { busy: true }).disabled).toEqual([true, true]);
    expect(row({}, { busy: true }).disabled).toEqual([true]);
    expect(row({}, { checked: 'We could not reach the payment service.' }).html).toContain('We could not reach the payment service.');
    expect(row({ needs_decision: true }, { checked: SENTENCE }).html.split(SENTENCE)).toHaveLength(2); // once, not twice
  });
});

describe('the two dialogs', () => {
  const payment = { clinic_name: 'Aarohan Physio' } as PaymentDetail;
  it('names the amount that is paid in addition', () => {
    const { title, text } = decisionTexts('send', REFUND, payment);
    expect(title).toBe('Send it as well');
    expect(text).toContain('₹500.00 goes to Aarohan Physio.');
    expect(text).toContain('in addition to the refund made in the Razorpay dashboard');
    expect(decisionTexts('send', REFUND, { ...payment, clinic_name: null }).text).toContain('no clinic yet');
  });
  it('says that nothing more is sent and nothing else changes', () => {
    const { title, text } = decisionTexts('drop', REFUND, payment);
    expect(title).toBe('Do not send it');
    expect(text).toContain('No more money is sent for this request.');
    expect(text).toContain('auto-debit and the tools stay as they are now');
  });
});

describe('the payment is loaded again', () => {
  afterEach(() => vi.restoreAllMocks());

  function hooks(answer: () => Promise<unknown>) {
    const calls: unknown[][] = [];
    const call = (...args: unknown[]) => (calls.push(args), answer());
    vi.spyOn(platform, 'platformApi').mockReturnValue({ checkWaitingRefund: call, decideRefund: call } as unknown as PlatformApi);
    const client = new QueryClient();
    const invalidated = vi.spyOn(client, 'invalidateQueries');
    let found!: { check: ReturnType<typeof useCheckWaitingRefund>; decide: ReturnType<typeof useDecideRefund> };
    const Probe = () => {
      found = { check: useCheckWaitingRefund('p1'), decide: useDecideRefund('p1') };
      return null;
    };
    renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <Probe />
      </QueryClientProvider>,
    );
    return { ...found, calls, reloaded: () => invalidated.mock.calls.some(([filter]) => (filter?.queryKey as string[])[0] === 'payments') };
  }
  const data = { refund_status: 'processed', needs_decision: false, message: 'x' };
  const down = () => Promise.reject(new PlatformApiError(502, { code: 'PAYMENT_PROVIDER_UNAVAILABLE', message: 'x' }));

  it('after success', async () => {
    const { check, decide, calls, reloaded } = hooks(async () => ({ data }));
    await check.mutateAsync('r1');
    expect(reloaded()).toBe(true);
    await decide.mutateAsync({ refundId: 'r1', action: 'send', reason: 'y' });
    expect(calls).toEqual([['p1', 'r1'], ['p1', 'r1', { action: 'send', reason: 'y' }]]);
  });

  it('after an error of a check', async () => {
    const { check, reloaded } = hooks(down);
    await expect(check.mutateAsync('r1')).rejects.toMatchObject({ status: 502 });
    expect(reloaded()).toBe(true);
  });

  it('after an error of a decision', async () => {
    const { decide, reloaded } = hooks(down);
    await expect(decide.mutateAsync({ refundId: 'r1', action: 'drop', reason: 'y' })).rejects.toMatchObject({ status: 502 });
    expect(reloaded()).toBe(true);
  });
});
