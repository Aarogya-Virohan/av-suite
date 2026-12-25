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
    expect(seen.map((s) => s.replace('/api/v1/platform', ''))).toEqual([
      'GET /payments?clinic=a+b&status=paid&needs_attention=true&page=1&page_size=25',
      'GET /payments',
      'GET /payments/p1',
      'POST /payments/p1/refund {"amount_paise":100,"expected_left_paise":200,"reason":"x"}',
      'POST /payments/p1/stop-auto-debit {"reason":"y"}',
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

  it('keeps its rows across a reload', async () => {
    const saved = JSON.parse(JSON.stringify(backend.exportState()));
    const again = new MockPlatformBackend({ now: () => new Date('2026-12-26T10:00:00Z'), state: saved });
    expect(again.exportState().payments).toEqual(saved.payments);
  });
});
