import { createServer, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { afterAll, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import type { PlatformApi } from './api';
import { createHttpPlatformApi } from './http';
import { MockPlatformBackend } from './mock/backend';

describe('http: /platform/payments', () => {
  let server: Server;
  let api: PlatformApi;
  const seen: string[] = [];

  beforeAll(async () => {
    server = createServer((req, res) => {
      let body = '';
      req.on('data', (c) => (body += c));
      req.on('end', () => {
        seen.push(`${req.method} ${req.url} ${body}`.trim());
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ data: null, meta: {} }));
      });
    });
    await new Promise<void>((resolve) => server.listen(0, resolve));
    api = createHttpPlatformApi(`http://127.0.0.1:${(server.address() as AddressInfo).port}`, () => 'tok', () => undefined);
  });
  afterAll(() => new Promise((resolve) => server.close(resolve)));

  it('uses the paths of the contract', async () => {
    await api.listPayments({ clinic: 'a b', status: 'paid', needs_attention: true, page: 1, page_size: 25 });
    await api.listPayments({ clinic: '', needs_attention: undefined });
    await api.getPayment('p1');
    await api.refundPayment('p1', { amount_paise: 100, expected_left_paise: 200, reason: 'x' });
    await api.stopAutoDebit('p1', { reason: 'y' });
    await api.checkWaitingRefund('p1', 'r/1');
    await api.decideRefund('p1', 'r1', { action: 'drop', reason: 'z' });
    expect(seen.map((s) => s.replace('/api/v1/platform', ''))).toEqual([
      'GET /payments?clinic=a+b&status=paid&needs_attention=true&page=1&page_size=25',
      'GET /payments',
      'GET /payments/p1',
      'POST /payments/p1/refund {"amount_paise":100,"expected_left_paise":200,"reason":"x"}',
      'POST /payments/p1/stop-auto-debit {"reason":"y"}',
      'POST /payments/p1/refunds/r%2F1/check',
      'POST /payments/p1/refunds/r1/decide {"action":"drop","reason":"z"}',
    ]);
  });
});

describe('mock: /platform/payments follows the contract', () => {
  let backend: MockPlatformBackend;
  let owner: PlatformApi;
  let support: PlatformApi;

  beforeEach(async () => {
    backend = new MockPlatformBackend({ now: () => new Date('2026-12-25T10:00:00Z') });
    const signIn = async (email: string) => {
      let token: string | null = null;
      const api = backend.api(() => token);
      const { data } = await api.login({ email, password: 'correct-horse' });
      token = (await api.verifyMfa({ challenge_token: data.challenge_token, code: '123456' })).data.access_token;
      return api;
    };
    owner = await signIn('onkar@av-console.mock');
    support = await signIn('support@av-console.mock');
  });

  it('has an example of every status and a payment without a clinic', async () => {
    const { data, meta } = await support.listPayments({ page_size: 100 });
    expect(meta.total).toBe(data.length);
    expect(new Set(data.map((p) => p.status))).toEqual(new Set(['paid', 'partly_refunded', 'refunded', 'disputed']));
    const [none] = data.filter((p) => p.clinic_id === null);
    expect((await support.getPayment(none.id)).data.email).toMatch(/^a\*\*\*@/);
    const flagged = (await support.listPayments({ needs_attention: true, page_size: 100 })).data;
    expect(flagged.length).toBeGreaterThan(3);
    expect(flagged.every((p) => p.attention.length > 0)).toBe(true);
    const some = (await support.listPayments({ clinic: data.find((p) => p.clinic_name)!.clinic_name!.toUpperCase() })).data;
    expect(some).toHaveLength(1);
  });

  it('lets Support change nothing', async () => {
    const [row] = (await support.listPayments({ status: 'paid' })).data;
    const body = { expected_left_paise: row.left_paise, reason: 'x' };
    await expect(support.refundPayment(row.id, body)).rejects.toMatchObject({ status: 403 });
    await expect(support.stopAutoDebit(row.id, { reason: 'x' })).rejects.toMatchObject({ status: 403 });
  });

  it('refunds once for one screen, and a stop that fails can be tried again', async () => {
    const row = (await owner.listPayments({ page_size: 100 })).data.find((p) => p.amount_paise === 177000 && p.can_refund)!;
    const part = { amount_paise: 7000, expected_left_paise: 177000, reason: 'x' };
    expect((await owner.refundPayment(row.id, part)).data.auto_debit).toBe('not_asked');
    await expect(owner.refundPayment(row.id, part)).rejects.toMatchObject({ status: 409, code: 'REFUND_CHANGED' });
    await expect(owner.refundPayment(row.id, { ...part, amount_paise: 170001, expected_left_paise: 170000 })).rejects.toMatchObject({ code: 'REFUND_TOO_HIGH' });
    const full = (await owner.refundPayment(row.id, { expected_left_paise: 170000, reason: 'x', close_tools: true })).data;
    expect(full).toMatchObject({ amount_paise: 170000, auto_debit: 'still_running', tools: { state: 'closed' } });
    expect((await owner.getPayment(row.id)).data).toMatchObject({ status: 'refunded', left_paise: 0, can_refund: false, auto_debit_runs: true });
    expect((await owner.stopAutoDebit(row.id, { reason: 'again' })).data.auto_debit).toBe('stopped');
    expect((await owner.getPayment(row.id)).data.attention).toEqual([]);
    expect((await owner.listAuditLogs({ action: 'payment.refund_processed' })).meta.total).toBe(2);
  });

  /** The seeded payment that was also refunded in the Razorpay dashboard. */
  const undecided = async (api: PlatformApi) => {
    const { data } = await api.listPayments({ needs_attention: true, page_size: 100 });
    const [row] = data.filter((p) => p.attention.some((a) => a.code === 'refund_decision'));
    const payment = (await api.getPayment(row.id)).data;
    return { payment, refund: payment.refunds.find((r) => r.needs_decision)! };
  };

  it('shows a refund that needs a decision, and Support decides nothing', async () => {
    const { payment, refund } = await undecided(support);
    expect(payment.attention.map((a) => a.code)).toEqual(['refund_decision']);
    expect(payment.refunds.filter((r) => r.needs_decision)).toHaveLength(1);
    await expect(support.checkWaitingRefund(payment.id, refund.id)).rejects.toMatchObject({ status: 403 });
    await expect(support.decideRefund(payment.id, refund.id, { action: 'send', reason: 'x' })).rejects.toMatchObject({ status: 403 });
    expect((await owner.checkWaitingRefund(payment.id, refund.id)).data).toMatchObject({ refund_status: 'requested', needs_decision: true });
    await expect(owner.decideRefund(payment.id, refund.id, { action: 'send', reason: ' ' })).rejects.toMatchObject({ status: 422 });
    await expect(owner.decideRefund(payment.id, 'other', { action: 'send', reason: 'x' })).rejects.toMatchObject({ status: 404 });
  });

  it.each([
    ['send', 'processed', 100000, 18000],
    ['drop', 'failed', 50000, 68000],
  ] as const)('decides with %s, once', async (action, status, refunded, left) => {
    const { payment, refund } = await undecided(owner);
    const { data } = await owner.decideRefund(payment.id, refund.id, { action, reason: 'x' });
    expect(data).toMatchObject({ refund_status: status, needs_decision: false });
    expect((await owner.getPayment(payment.id)).data).toMatchObject({ refunded_paise: refunded, left_paise: left, open_refund_paise: 0, attention: [] });
    await expect(owner.decideRefund(payment.id, refund.id, { action, reason: 'x' })).rejects.toMatchObject({ status: 409, code: 'REFUND_DECIDED' });
    const code = action === 'send' ? 'payment.refund_send_again' : 'payment.refund_dropped';
    expect((await owner.listAuditLogs({ action: code })).meta.total).toBe(1);
  });

  it('checks a waiting refund again', async () => {
    const { data } = await owner.listPayments({ needs_attention: true, page_size: 100 });
    const { id } = data.find((p) => p.attention.some((a) => a.code === 'refund_open'))!;
    const [refund] = (await owner.getPayment(id)).data.refunds;
    expect(refund.needs_decision).toBe(false);
    for (let i = 0; i < 2; i += 1) expect((await owner.checkWaitingRefund(id, refund.id)).data.refund_status).toBe('processed');
    expect((await owner.getPayment(id)).data).toMatchObject({ refunded_paise: 100000, attention: [] });
  });

  it('keeps its rows across a reload', async () => {
    const saved = JSON.parse(JSON.stringify(backend.exportState()));
    const again = new MockPlatformBackend({ now: () => new Date('2026-12-26T10:00:00Z'), state: saved });
    expect(again.exportState().payments).toEqual(saved.payments);
  });
});
