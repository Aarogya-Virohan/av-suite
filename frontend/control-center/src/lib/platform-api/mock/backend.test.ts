import { describe, expect, it, beforeEach } from 'vitest';
import { MockPlatformBackend } from './backend';
import type { PlatformApi } from '../api';
import { PlatformApiError } from '../errors';

const NOW = new Date('2026-11-19T10:00:00.000Z');

async function signIn(backend: MockPlatformBackend, email: string) {
  let token: string | null = null;
  const api = backend.api(() => token);
  const challenge = await api.login({ email, password: 'correct-horse' });
  const session = await api.verifyMfa({ challenge_token: challenge.data.challenge_token, code: '123456' });
  token = session.data.access_token;
  return { api, operator: session.data.operator };
}

async function expectError(promise: Promise<unknown>, status: number, code: string) {
  const error = await promise.then(() => null, (e: unknown) => e);
  expect(error).toBeInstanceOf(PlatformApiError);
  expect((error as PlatformApiError).status).toBe(status);
  expect((error as PlatformApiError).code).toBe(code);
}

describe('mock platform backend', () => {
  let backend: MockPlatformBackend;
  let owner: PlatformApi;
  let support: PlatformApi;

  beforeEach(async () => {
    backend = new MockPlatformBackend({ now: () => NOW });
    owner = (await signIn(backend, 'onkar@av-console.mock')).api;
    support = (await signIn(backend, 'support@av-console.mock')).api;
  });

  it('gives no token without MFA and rejects a bad code', async () => {
    const api = backend.api(() => null);
    const challenge = await api.login({ email: 'daman@av-console.mock', password: 'correct-horse' });
    expect(challenge.data).not.toHaveProperty('access_token');
    await expectError(api.verifyMfa({ challenge_token: challenge.data.challenge_token, code: '12ab' }), 401, 'MFA_INVALID');
    await expectError(api.getOverview(), 401, 'UNAUTHORIZED');
  });

  it('flags first-login enrolment and never returns an MFA secret', async () => {
    const api = backend.api(() => null);
    const challenge = await api.login({ email: 'new.support@av-console.mock', password: 'correct-horse' });
    expect(challenge.data.mfa_enrolment_required).toBe(true);
    expect(challenge.data.otpauth_uri ?? null).toBeNull();
  });

  it('paginates with the backend envelope and caps page_size', async () => {
    const res = await owner.listOrganizations({ page: 1, page_size: 5 });
    expect(res.data).toHaveLength(5);
    expect(res.meta).toEqual({ total: expect.any(Number), page: 1, page_size: 5 });
    await expectError(owner.listOrganizations({ page_size: 101 }), 422, 'VALIDATION_ERROR');
  });

  it('serves the catalog without clinical-decision-support', async () => {
    const res = await owner.listProducts();
    expect(res.data.map((p) => p.key)).toEqual(['crm', 'exercise-library', 'exercise-prescription', 'posture-tool', 'psycho-social-screening']);
  });

  it('blocks every mutation for Support with 403 (acceptance 3)', async () => {
    const org = (await support.listOrganizations({ page_size: 1 })).data[0];
    await expectError(support.suspendOrganization(org.id, { reason: 'test' }), 403, 'FORBIDDEN');
    await expectError(support.listOperators({}), 403, 'FORBIDDEN');
  });

  it('requires a reason and writes exactly one audit row per mutation (acceptance 9)', async () => {
    const org = (await owner.listOrganizations({ status: 'active', page_size: 1 })).data[0];
    await expectError(owner.suspendOrganization(org.id, { reason: '   ' }), 422, 'VALIDATION_ERROR');
    const before = (await owner.listAuditLogs({ page_size: 100 })).meta.total;
    await owner.suspendOrganization(org.id, { reason: 'Contract paused' });
    const after = await owner.listAuditLogs({ page_size: 1 });
    expect(after.meta.total).toBe(before + 1);
    expect(after.data[0]).toMatchObject({ action: 'organization.suspended', organization_id: org.id, reason: 'Contract paused' });
  });

  it('treats entitlements outside their window as not effective (acceptance 7)', async () => {
    const org = (await owner.listOrganizations({ page_size: 1 })).data[0];
    const clinic = (await owner.getOrganization(org.id)).data.clinics[0];
    const past = await owner.setClinicProduct(clinic.id, 'posture-tool', {
      status: 'enabled', valid_from: '2026-01-01T00:00:00Z', valid_until: '2026-11-01T00:00:00Z', reason: 'trial ended',
    });
    expect(past.data.is_effective).toBe(false);
    const future = await owner.setClinicProduct(clinic.id, 'posture-tool', {
      status: 'enabled', valid_from: '2026-12-01T00:00:00Z', valid_until: null, reason: 'starts next month',
    });
    expect(future.data.is_effective).toBe(false);
    await expectError(
      owner.setClinicProduct(clinic.id, 'posture-tool', { status: 'enabled', valid_from: '2026-12-01T00:00:00Z', valid_until: '2026-11-30T00:00:00Z', reason: 'x' }),
      422,
      'VALIDATION_ERROR',
    );
    await expectError(owner.setClinicProduct(clinic.id, 'clinical-decision-support', { status: 'enabled', valid_from: null, valid_until: null, reason: 'x' }), 404, 'NOT_FOUND');
  });

  it('invalidates a deactivated operator token (acceptance 4)', async () => {
    const { operator } = await signIn(backend, 'support@av-console.mock');
    await owner.updateOperator(operator.id, { is_active: false, reason: 'left the company' });
    await expectError(support.getOverview(), 401, 'UNAUTHORIZED');
  });

  describe('operator rules: take access away in the console, give access via CLI', () => {
    const find = async (email: string) => (await owner.listOperators({})).data.find((o) => o.email === email)!;

    it('blocks every role change with 403, both directions', async () => {
      const daman = await find('daman@av-console.mock');
      const sup = await find('support@av-console.mock');
      await expectError(owner.updateOperator(daman.id, { role: 'support', reason: 'x' }), 403, 'FORBIDDEN');
      await expectError(owner.updateOperator(sup.id, { role: 'owner', reason: 'x' }), 403, 'FORBIDDEN');
      expect((await owner.listAuditLogs({ action: 'operator.deactivated' })).meta.total).toBe(0);
    });

    it('lets an Owner deactivate another Owner (kill switch), audited', async () => {
      const daman = await find('daman@av-console.mock');
      const res = await owner.updateOperator(daman.id, { is_active: false, reason: 'lost laptop' });
      expect(res.data.is_active).toBe(false);
      const row = (await owner.listAuditLogs({ action: 'operator.deactivated', page_size: 1 })).data[0];
      expect(row).toMatchObject({ reason: 'lost laptop', details: { before: { is_active: true }, after: { is_active: false } } });
    });

    it('blocks self-deactivation', async () => {
      const me = await find('onkar@av-console.mock');
      await expectError(owner.updateOperator(me.id, { is_active: false, reason: 'x' }), 422, 'VALIDATION_ERROR');
    });

    it('blocks deactivating the last active Owner', async () => {
      await owner.updateOperator((await find('daman@av-console.mock')).id, { is_active: false, reason: 'x' });
      await owner.updateOperator((await find('shivank@av-console.mock')).id, { is_active: false, reason: 'x' });
      // Onkar is now the only active Owner.
      await expectError(owner.updateOperator((await find('onkar@av-console.mock')).id, { is_active: false, reason: 'x' }), 409, 'CONFLICT');
    });

    it('allows Support reactivation but not Owner reactivation', async () => {
      const sup = await find('new.support@av-console.mock');
      await owner.updateOperator(sup.id, { is_active: false, reason: 'x' });
      expect((await owner.updateOperator(sup.id, { is_active: true, reason: 'back from leave' })).data.is_active).toBe(true);
      const daman = await find('daman@av-console.mock');
      await owner.updateOperator(daman.id, { is_active: false, reason: 'x' });
      await expectError(owner.updateOperator(daman.id, { is_active: true, reason: 'x' }), 403, 'FORBIDDEN');
    });
  });

  it('writes before and after on every mutation audit row', async () => {
    const org = (await owner.listOrganizations({ status: 'active', page_size: 2 })).data;
    const detail = (await owner.getOrganization(org[0].id)).data;
    const supportOp = (await owner.listOperators({})).data.find((o) => o.role === 'support' && o.is_active)!;
    const created = (await owner.createOrganization({ name: 'Audit Test Org', slug: 'audit-test-org', type: 'clinic', reason: 'r' })).data;
    await owner.updateOrganization(created.id, { name: 'Audit Test Org 2', reason: 'r' });
    await owner.suspendOrganization(created.id, { reason: 'r' });
    await owner.activateOrganization(created.id, { reason: 'r' });
    const branch = (await owner.createClinic(created.id, { name: 'Audit Branch', slug: 'audit-branch', type: 'clinic', reason: 'r' })).data;
    await owner.suspendClinic(branch.id, { reason: 'r' });
    await owner.activateClinic(branch.id, { reason: 'r' });
    await owner.setClinicProduct(branch.id, 'crm', { status: 'enabled', valid_from: null, valid_until: null, reason: 'r' });
    await owner.mergeOrganization(created.id, { source_organization_id: org[1].id, reason: 'r' });
    await owner.updateOperator(supportOp.id, { name: 'Renamed Support', reason: 'r' });
    void detail;
    const rows = (await owner.listAuditLogs({ page_size: 10 })).data;
    expect(rows.map((r) => r.action).sort()).toEqual(
      [
        'organization.created', 'organization.updated', 'organization.suspended', 'organization.active', 'clinic.created',
        'clinic.suspended', 'clinic.active', 'entitlement.updated', 'organization.merged', 'operator.updated',
      ].sort(),
    );
    for (const row of rows) {
      expect(row.details, row.action).toHaveProperty('before');
      expect(row.details, row.action).toHaveProperty('after');
      expect(row.details.after, row.action).not.toBeNull();
      expect(row.target_name, row.action).toBeTruthy();
    }
    const opRow = rows.find((r) => r.action === 'operator.updated')!;
    expect(opRow.details).toMatchObject({ before: { name: supportOp.name }, after: { name: 'Renamed Support' } });
  });

  it('keeps usage history when a clinic or organization is suspended or a tool changes', async () => {
    const org = (await owner.listOrganizations({ type: 'chain', status: 'active', page_size: 1 })).data[0];
    const clinic = (await owner.getOrganization(org.id)).data.clinics[0];
    const before = (await owner.getClinic(clinic.id)).data.usage.total_events;
    const overviewBefore = (await owner.getOverview()).data.usage_last_30_days;
    expect(before).toBeGreaterThan(0);
    await owner.suspendClinic(clinic.id, { reason: 'r' });
    await owner.suspendOrganization(org.id, { reason: 'r' });
    await owner.setClinicProduct(clinic.id, 'crm', { status: 'disabled', valid_from: null, valid_until: null, reason: 'r' });
    expect((await owner.getClinic(clinic.id)).data.usage.total_events).toBe(before);
    expect((await owner.getOverview()).data.usage_last_30_days).toBe(overviewBefore);
  });

  it('treats an end date as inclusive through the end of that IST day', async () => {
    const org = (await owner.listOrganizations({ page_size: 1 })).data[0];
    const clinic = (await owner.getOrganization(org.id)).data.clinics[0];
    // NOW = 19 Nov 15:30 IST; end date 19 Nov -> stored bound 20 Nov 00:00 IST.
    const res = await owner.setClinicProduct(clinic.id, 'posture-tool', {
      status: 'enabled', valid_from: null, valid_until: '2026-11-19T18:30:00.000Z', reason: 'last day today',
    });
    expect(res.data.is_effective).toBe(true);
  });

  it('never exposes patient fields', async () => {
    const org = (await owner.listOrganizations({ page_size: 1 })).data[0];
    const clinic = (await owner.getClinic((await owner.getOrganization(org.id)).data.clinics[0].id)).data;
    const text = JSON.stringify([clinic, await owner.getOverview(), await owner.getUsage({ page_size: 100 })]).toLowerCase();
    expect(text).not.toMatch(/patient_name|"phone"|diagnosis|first_name/);
  });
});

describe('mock state persistence', () => {
  it('restores data and sessions from exportState', async () => {
    const first = new MockPlatformBackend({ now: () => NOW });
    const { api } = await signIn(first, 'onkar@av-console.mock');
    const org = (await api.listOrganizations({ status: 'active', page_size: 1 })).data[0];
    await api.suspendOrganization(org.id, { reason: 'persist check' });
    const second = new MockPlatformBackend({ now: () => NOW, state: JSON.parse(JSON.stringify(first.exportState())) });
    const token = [...(first.exportState().sessions)][0][0];
    const again = second.api(() => token);
    expect((await again.getOrganization(org.id)).data.status).toBe('suspended');
  });
});

describe('clinic onboarding (D-045 .. D-047)', () => {
  let backend: MockPlatformBackend;
  let owner: PlatformApi;
  let support: PlatformApi;

  const body = (over: Record<string, unknown> = {}) => ({
    name: 'Sahaj Physio',
    code: 'sjp',
    type: 'clinic' as const,
    tools: ['crm'],
    owner: { first_name: 'Asha', last_name: 'Rao', email: 'Asha.Rao@Example.com' },
    reason: 'New customer',
    ...over,
  });

  beforeEach(async () => {
    backend = new MockPlatformBackend({ now: () => NOW });
    owner = (await signIn(backend, 'onkar@av-console.mock')).api;
    support = (await signIn(backend, 'support@av-console.mock')).api;
  });

  it('creates clinic + owner, returns the temp password once and leaves no secret in audit or reads', async () => {
    const res = await owner.onboardClinic(body());
    expect(res.data.clinic.code).toBe('SJP');
    expect(res.data.owner.email).toBe('asha.rao@example.com');
    expect(res.data.temp_password.length).toBeGreaterThanOrEqual(10);
    const detail = await owner.getClinic(res.data.clinic.id);
    expect(JSON.stringify(detail)).not.toContain(res.data.temp_password);
    const audit = await owner.listAuditLogs({ clinic_id: res.data.clinic.id });
    expect(audit.data.map((a) => a.action)).toContain('clinic.onboarded');
    expect(JSON.stringify(audit)).not.toContain(res.data.temp_password);
    expect(detail.data.products.map((p) => p.product_key)).toEqual(['crm']);
  });

  it('lets an operator set and clear the title of an existing owner', async () => {
    const res = await owner.onboardClinic(body({ code: 'TTL', name: 'Title Clinic', owner: { first_name: 'Ravi', last_name: 'Shah', email: 'ravi.shah@example.com' } }));
    const id = res.data.clinic.id;
    expect((await owner.setOwnerTitle(id, { name_prefix: 'Dr.' })).data.name).toBe('Dr. Ravi Shah');
    const detail = (await owner.getClinic(id)).data;
    expect(detail.owner_name).toBe('Dr. Ravi Shah');
    expect(detail.owner_name_prefix).toBe('Dr.');
    expect((await owner.setOwnerTitle(id, { name_prefix: null })).data.name).toBe('Ravi Shah');
  });

  it('keeps the owner title and shows it with the owner name', async () => {
    const res = await owner.onboardClinic(body({ owner: { name_prefix: 'Dr.', first_name: 'Asha', last_name: 'Rao', email: 'dr.asha@example.com' } }));
    expect(res.data.owner.name).toBe('Dr. Asha Rao');
    expect((await owner.getClinic(res.data.clinic.id)).data.owner_name).toBe('Dr. Asha Rao');
    await expectError(
      owner.onboardClinic(body({ code: 'ZZ8', name: 'Other', owner: { name_prefix: 'Sir', first_name: 'A', last_name: 'B', email: 'sir@example.com' } })),
      422,
      'VALIDATION_ERROR',
    );
  });

  it('refuses a taken code (any case) and a taken owner email with 409', async () => {
    await owner.onboardClinic(body());
    await expectError(owner.onboardClinic(body({ name: 'Other', owner: { first_name: 'B', last_name: 'C', email: 'b@example.com' } })), 409, 'code_taken');
    await expectError(owner.onboardClinic(body({ code: 'ZZ9', name: 'Other' })), 409, 'email_taken');
  });

  it('validates code, owner and reason, and keeps Support out', async () => {
    await expectError(owner.onboardClinic(body({ code: 'A' })), 422, 'VALIDATION_ERROR');
    await expectError(owner.onboardClinic(body({ code: 'TOOLONG7' })), 422, 'VALIDATION_ERROR');
    await expectError(owner.onboardClinic(body({ reason: ' ' })), 422, 'VALIDATION_ERROR');
    await expectError(owner.onboardClinic(body({ owner: { first_name: 'A', last_name: 'B', email: 'nope' } })), 422, 'VALIDATION_ERROR');
    await expectError(support.onboardClinic(body()), 403, 'FORBIDDEN');
  });

  it('resets the owner password with a new value each time', async () => {
    const created = await owner.onboardClinic(body());
    const a = await owner.resetOwnerPassword(created.data.clinic.id);
    const b = await owner.resetOwnerPassword(created.data.clinic.id);
    expect(a.data.temp_password).not.toBe(b.data.temp_password);
    expect(a.data.temp_password).not.toBe(created.data.temp_password);
    await expectError(support.resetOwnerPassword(created.data.clinic.id), 403, 'FORBIDDEN');
  });

  it('changes the code before the first document and refuses after it', async () => {
    const created = await owner.onboardClinic(body());
    const changed = await owner.changeClinicCode(created.data.clinic.id, { code: 'NEW1', reason: 'Typo' });
    expect(changed.data.code).toBe('NEW1');
    await expectError(owner.changeClinicCode(created.data.clinic.id, { code: 'NEW1X!', reason: 'x' }), 422, 'VALIDATION_ERROR');
    const used = (await owner.listOrganizations({ page_size: 100 })).data.flatMap((o) => [o.id]);
    const clinics = (await Promise.all(used.map((id) => owner.getOrganization(id)))).flatMap((o) => o.data.clinics);
    const withActivity = clinics.find((c) => c.last_activity_at !== null)!;
    await expectError(owner.changeClinicCode(withActivity.id, { code: 'ABCD', reason: 'x' }), 409, 'code_locked');
    await expectError(owner.changeClinicCode(created.data.clinic.id, { code: withActivity.code ?? 'ZZ', reason: 'x' }), 409, 'code_taken');
  });
});
