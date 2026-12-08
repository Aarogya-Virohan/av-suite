import { createServer, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createHttpPlatformApi } from './http';
import { toPlatformApiError } from './http-errors';
import { MockPlatformBackend } from './mock/backend';
import { PlatformApiError } from './errors';
import type { PlatformApi } from './api';
import { homePathFor } from '@/store/session';

const envelope = (code: string, message: string) => ({ data: null, meta: { error: { code, message, details: {} } } });

/* ------------------------------ http adapter ------------------------------ */

let server: Server;
let baseUrl: string;
let seen: { method: string; url: string; auth: string | undefined; body: string }[] = [];
let reply: { status: number; body: unknown } = { status: 200, body: {} };

beforeAll(async () => {
  server = createServer((req, res) => {
    const chunks: Buffer[] = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      seen.push({ method: req.method ?? '', url: req.url ?? '', auth: req.headers.authorization, body: Buffer.concat(chunks).toString() });
      res.statusCode = reply.status;
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify(reply.body));
    });
  });
  await new Promise<void>((r) => server.listen(0, '127.0.0.1', r));
  baseUrl = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
afterAll(() => new Promise<void>((r) => server.close(() => r())));
beforeEach(() => {
  seen = [];
  reply = { status: 200, body: {} };
});

describe('change password: http adapter', () => {
  it('posts the three values to the change-password route with the token', async () => {
    const api = createHttpPlatformApi(baseUrl, () => 'tok', vi.fn());
    reply = { status: 200, body: { data: { access_token: 'new', token_type: 'bearer', expires_in: 1, operator: {} }, meta: {} } };
    const result = await api.changePassword({ current_password: 'old-pass-1', new_password: 'new-pass-12', mfa_code: '123456' });
    expect(result.data.access_token).toBe('new');
    expect(seen).toHaveLength(1);
    expect(`${seen[0].method} ${seen[0].url}`).toBe('POST /api/v1/platform/auth/change-password');
    expect(seen[0].auth).toBe('Bearer tok');
    expect(JSON.parse(seen[0].body)).toEqual({ current_password: 'old-pass-1', new_password: 'new-pass-12', mfa_code: '123456' });
  });

  it('tells the console when a new password is still due, and does not sign the person out', async () => {
    const onUnauthorized = vi.fn();
    const onPasswordChangeRequired = vi.fn();
    const api = createHttpPlatformApi(baseUrl, () => 'tok', onUnauthorized, onPasswordChangeRequired);
    reply = { status: 403, body: envelope('PASSWORD_CHANGE_REQUIRED', 'Please choose a new password before you continue.') };
    const error = await api.getOverview().then(() => null, (e: unknown) => e);
    expect(error).toBeInstanceOf(PlatformApiError);
    expect((error as PlatformApiError).code).toBe('PASSWORD_CHANGE_REQUIRED');
    expect(onPasswordChangeRequired).toHaveBeenCalledTimes(1);
    expect(onUnauthorized).not.toHaveBeenCalled();
    // An ordinary 403 does not trigger it.
    reply = { status: 403, body: envelope('FORBIDDEN', 'Forbidden') };
    await api.getOverview().catch(() => null);
    expect(onPasswordChangeRequired).toHaveBeenCalledTimes(1);
  });
});

/* ------------------------------ error messages ------------------------------ */

describe('change password: backend answers become calm messages under the right field', () => {
  it('policy, wrong current password and code problems point at their field', () => {
    expect(toPlatformApiError(422, envelope('PASSWORD_POLICY', 'Use at least 10 characters.'))).toMatchObject({
      status: 422, code: 'PASSWORD_POLICY', message: 'Use at least 10 characters.', field: 'new_password',
    });
    expect(toPlatformApiError(400, envelope('CURRENT_PASSWORD_INCORRECT', 'The current password is not correct.'))).toMatchObject({
      status: 400, message: 'The current password is not correct.', field: 'current_password',
    });
    expect(toPlatformApiError(422, envelope('MFA_REQUIRED', 'Enter the 6-digit code from your authenticator app.'))).toMatchObject({ field: 'mfa_code' });
    expect(toPlatformApiError(400, envelope('MFA_INVALID', 'That code did not work. Wait for a new code in your authenticator app and try again.'))).toMatchObject({
      status: 400, field: 'mfa_code',
    });
  });

  it('a limit answer keeps the server wording and no field', () => {
    expect(toPlatformApiError(429, envelope('RATE_LIMITED', 'Too many attempts. Please wait 10 minutes and try again.'))).toMatchObject({
      status: 429, code: 'RATE_LIMITED', message: 'Too many attempts. Please wait 10 minutes and try again.', field: null,
    });
  });
});

/* ------------------------------ mock backend ------------------------------ */

const NOW = new Date('2026-12-07T10:00:00.000Z');

async function expectError(promise: Promise<unknown>, status: number, code: string) {
  const error = await promise.then(() => null, (e: unknown) => e);
  expect(error).toBeInstanceOf(PlatformApiError);
  expect((error as PlatformApiError).status).toBe(status);
  expect((error as PlatformApiError).code).toBe(code);
}

async function signIn(backend: MockPlatformBackend, email: string) {
  let token: string | null = null;
  const api: PlatformApi = backend.api(() => token);
  const challenge = await api.login({ email, password: 'starter-pass' });
  const session = await api.verifyMfa({ challenge_token: challenge.data.challenge_token, code: '123456' });
  token = session.data.access_token;
  return { api, operator: session.data.operator, setToken: (t: string) => (token = t) };
}

describe('change password: mock backend follows the server rules', () => {
  it('forced flow: every other call is 403 until the password is changed', async () => {
    const backend = new MockPlatformBackend({ now: () => NOW });
    const { api, operator, setToken } = await signIn(backend, 'new.support@av-console.mock');
    expect(operator.must_change_password).toBe(true);
    expect(homePathFor(operator)).toBe('/account/password');
    await expectError(api.getOverview(), 403, 'PASSWORD_CHANGE_REQUIRED');
    await expectError(api.listOrganizations({}), 403, 'PASSWORD_CHANGE_REQUIRED');
    await expectError(api.listProducts(), 403, 'PASSWORD_CHANGE_REQUIRED');

    const changed = await api.changePassword({ current_password: 'starter-pass', new_password: 'a-better-pass-1', mfa_code: '654321' });
    expect(changed.data.operator.must_change_password).toBe(false);
    expect(homePathFor(changed.data.operator)).toBe('/overview');
    // The old token is finished, the new one works.
    await expectError(api.getOverview(), 401, 'UNAUTHORIZED');
    setToken(changed.data.access_token);
    await expect(api.getOverview()).resolves.toBeTruthy();
  });

  it('refuses a weak password, a missing or bad code and a wrong current password', async () => {
    const backend = new MockPlatformBackend({ now: () => NOW });
    const { api } = await signIn(backend, 'onkar@av-console.mock');
    const good = { current_password: 'starter-pass', new_password: 'a-better-pass-1', mfa_code: '654321' };
    await expectError(api.changePassword({ ...good, new_password: 'short' }), 422, 'PASSWORD_POLICY');
    await expectError(api.changePassword({ ...good, new_password: 'onkar@av-console.mock' }), 422, 'PASSWORD_POLICY');
    await expectError(api.changePassword({ ...good, new_password: 'starter-pass' }), 422, 'PASSWORD_POLICY');
    await expectError(api.changePassword({ ...good, mfa_code: '' }), 422, 'MFA_REQUIRED');
    await expectError(api.changePassword({ ...good, mfa_code: '12ab' }), 400, 'MFA_INVALID');
    await expectError(api.changePassword({ ...good, current_password: 'x' }), 400, 'CURRENT_PASSWORD_INCORRECT');
    // Nothing above ended the session.
    await expect(api.getOverview()).resolves.toBeTruthy();
  });

  it('ends the operator\'s other sessions', async () => {
    const backend = new MockPlatformBackend({ now: () => NOW });
    const first = await signIn(backend, 'daman@av-console.mock');
    const second = await signIn(backend, 'daman@av-console.mock');
    await expect(second.api.getOverview()).resolves.toBeTruthy();
    await first.api.changePassword({ current_password: 'starter-pass', new_password: 'a-better-pass-1', mfa_code: '654321' });
    await expectError(second.api.getOverview(), 401, 'UNAUTHORIZED');
  });
});

/* ------------------------------ UI copy rule ------------------------------ */

describe('UI copy rule (permanent): calm, simple words only', () => {
  const root = resolve(__dirname, '../..');
  const files = [
    'app/(console)/account/password/page.tsx',
    'components/layout/AccountMenu.tsx',
    'components/layout/ConsoleShell.tsx',
  ];
  // "danger" as a colour class (border-danger, text-danger) is styling, not a word the person reads.
  const banned = /(?<![\w-])(risky|danger|warning|fatal|denied|expired|unauthorized|forbidden)(?![\w-])/i;

  it.each(files)('%s has none of the banned words', (file) => {
    const source = readFileSync(resolve(root, file), 'utf8');
    expect(source.match(banned)?.[0] ?? null).toBeNull();
  });

  it('the new server messages are free of banned words and error codes', () => {
    const messages = [
      'Please choose a new password before you continue.',
      'Use at least 10 characters.',
      'The password cannot be only spaces.',
      'The password cannot be your email address.',
      'Choose a password different from your current one.',
      'The current password is not correct.',
      'Enter the 6-digit code from your authenticator app.',
      'That code did not work. Wait for a new code in your authenticator app and try again.',
      'Too many attempts. Please wait 10 minutes and try again.',
    ];
    for (const message of messages) {
      expect(message.match(banned)?.[0] ?? null).toBeNull();
      expect(message).not.toMatch(/[A-Z]{2,}_[A-Z_]+/);
    }
  });
});
