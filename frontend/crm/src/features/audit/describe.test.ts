import { describe, expect, it } from 'vitest';
import { AuditLog } from '../../types/api';
import { auditTime, describeAudit, plainValue } from './describe';

const ID = '4f0c2f6e-9a4b-4f55-9d6e-1b1f3a2c7d10';
const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;

const log = (action: string, entity_type: string, details: Record<string, unknown> = {}, context: Partial<NonNullable<AuditLog['context']>> = {}) =>
  ({
    id: ID, clinic_id: ID, user_id: ID, entity_id: ID, action, entity_type, details,
    created_at: '2026-12-03T08:10:00Z',
    context: { actor: 'Admin2 User', names: {}, ...context },
  }) as AuditLog;

const sentence = (entry: AuditLog) => {
  const line = describeAudit(entry);
  return `${line.actor} ${line.action}`;
};

describe('audit rows in plain language', () => {
  it('writes the discount sentence with the invoice number', () => {
    const line = describeAudit(log('create', 'invoice', { patient_id: ID, total_amount: '750.00' }, {
      record: 'INV-2627-000012', patient: 'Riya Sharma (ASC-000003)',
      discount: { amount: '250.00', percent: '25.00', reason: 'Senior citizen' },
    }));
    expect(`${line.actor} ${line.action}`).toBe('Admin2 User gave 25% discount on invoice INV-2627-000012');
    expect(line.patient).toBe('Riya Sharma (ASC-000003)');
    expect(line.changes).toContainEqual({ label: 'Discount', after: '25% (₹250.00)' });
    expect(line.changes).toContainEqual({ label: 'Reason', after: 'Senior citizen' });
  });

  it('uses rupees for a discount given as an amount', () => {
    expect(sentence(log('create', 'invoice', {}, { record: 'INV-1', discount: { amount: '50.00' } })))
      .toBe('Admin2 User gave ₹50.00 discount on invoice INV-1');
  });

  it('reads discount edits and cancellations from the stored changes', () => {
    const ctx = { record: 'INV-1' };
    expect(sentence(log('update', 'invoice', { changes: { discount_amount: ['0.00', '100.00'], discount_percent: [null, '10.00'] } }, ctx)))
      .toBe('Admin2 User gave 10% discount on invoice INV-1');
    expect(sentence(log('update', 'invoice', { changes: { discount_amount: ['100.00', '200.00'] } }, ctx)))
      .toBe('Admin2 User changed the discount on invoice INV-1 to ₹200.00');
    expect(sentence(log('update', 'invoice', { changes: { discount_amount: ['100.00', '0.00'] } }, ctx)))
      .toBe('Admin2 User removed the discount on invoice INV-1');
    const cancelled = describeAudit(log('update', 'invoice', { changes: { status: ['issued', 'cancelled'] }, cancel_reason: 'Wrong patient' }, ctx));
    expect(cancelled.action).toBe('cancelled invoice INV-1');
    expect(cancelled.changes).toEqual([
      { label: 'Status', before: 'Issued', after: 'Cancelled' },
      { label: 'Reason', after: 'Wrong patient' },
    ]);
  });

  it('names the user for password, access and removal rows', () => {
    const target = { target: 'Meera Nair' };
    expect(sentence(log('password_reset', 'user', {}, target))).toBe('Admin2 User reset the password of Meera Nair');
    expect(sentence(log('password_change', 'user'))).toBe('Admin2 User changed their own password');
    expect(sentence(log('delete_user', 'users', {}, target))).toBe('Admin2 User removed user Meera Nair');
    const tools = describeAudit(log('set_tool_access', 'user_permissions', {
      target_user_id: ID, tools_before: { 'posture-tool': false, 'exercise-library': true }, tools_after: { 'posture-tool': true, 'exercise-library': true },
    }, target));
    expect(tools.action).toBe('changed tool access for Meera Nair: Posture Analysis on');
    expect(tools.changes).toEqual([{ label: 'Posture Analysis', before: 'Off', after: 'On' }]);
    expect(describeAudit(log('grant_permission', 'user_permissions', { capability_key: 'patients.view', scope: 'own' }, target)).action)
      .toBe('set the permission "View Patients" of Meera Nair to Own records only');
  });

  it('does not repeat a patient the sentence already names', () => {
    const line = describeAudit(log('delete', 'patient', { deleted_by: ID }, { patient: 'Riya Sharma (ASC-000003)' }));
    expect(line.action).toBe('deleted patient Riya Sharma (ASC-000003)');
    expect(line.patient).toBeNull();
    expect(line.changes).toEqual([]);
  });

  it('shows before and after values with names in place of ids', () => {
    const line = describeAudit(log('update', 'appointment', { changes: { therapist_id: [ID, null], status: ['scheduled', 'no_show'] } }, { names: { [ID]: 'Meera Nair' } }));
    expect(line.changes).toEqual([
      { label: 'Therapist', before: 'Meera Nair', after: 'empty' },
      { label: 'Status', before: 'Scheduled', after: 'No show' },
    ]);
  });

  it('never prints a uuid, a payload or an image, even for records it cannot name', () => {
    const rows: [string, string][] = [
      ['create', 'patient'], ['view', 'patient'], ['update', 'patient'], ['delete', 'patient'],
      ['create', 'user'], ['password_change', 'user'], ['password_reset', 'user'], ['password_change_failed', 'user'], ['login_failed', 'user'],
      ['delete_user', 'users'], ['set_tool_access', 'user_permissions'], ['grant_permission', 'user_permissions'], ['revoke_permission', 'user_permissions'],
      ['create', 'appointment'], ['update', 'appointment'], ['cancel', 'appointment'],
      ['create', 'lead'], ['update', 'lead'], ['convert', 'lead'], ['delete', 'lead'],
      ['create', 'invoice'], ['update', 'invoice'], ['delete', 'invoice'], ['download', 'invoice'], ['create', 'payment'], ['void', 'payment'],
      ['upload', 'document'], ['download', 'document'], ['delete', 'document'],
      ['create', 'prescription'], ['update', 'prescription'], ['delete', 'prescription'], ['generate_pdf', 'prescription'], ['download', 'prescription'],
      ['create', 'soap_assessment'], ['update', 'soap_assessment'], ['create', 'treatment_session'], ['update', 'treatment_session'], ['delete', 'treatment_session'],
      ['create', 'fee_item'], ['update', 'fee_item'], ['delete', 'fee_item'], ['create', 'clinic'], ['update', 'clinic'],
      ['psychosocial.assigned', 'psychosocial_assignment'], ['psychosocial.new_link_requested', 'psychosocial_assignment'], ['psychosocial.new_link_approved', 'psychosocial_assignment'], ['psychosocial.new_link_declined', 'psychosocial_assignment'], ['psychosocial.result_viewed', 'psychosocial_session'],
      ['psychosocial.data_deleted', 'patient'], ['psychosocial.report_generated', 'patient'], ['psychosocial.aggregates_exported', 'clinic'],
      ['product_installed', 'marketplace_product'], ['bundle_installed', 'marketplace_bundle'], ['export', 'leads'], ['something_new', 'future_thing'],
    ];
    for (const [action, entity] of rows) {
      const line = describeAudit(log(action, entity, {
        patient_id: ID, invoice_id: ID, payment_id: ID, target_user_id: ID, deleted_by: ID, contact_id: ID,
        changes: { assigned_to: [ID, `see ${ID}`], branding_logo_url: [null, 'data:image/png;base64,AAAA'] },
      }));
      const text = JSON.stringify(line);
      expect(text, `${entity}:${action}`).not.toMatch(UUID);
      expect(text).not.toContain('base64');
      expect(line.action.length).toBeGreaterThan(5);
    }
  });

  it('writes plain sentences for new screening link requests', () => {
    const forPatient = { patient: 'Riya Sharma (ASC-000003)' };
    expect(sentence(log('psychosocial.new_link_requested', 'psychosocial_assignment', {}, forPatient))).toMatch(/^Admin2 User asked for a new screening link/);
    expect(sentence(log('psychosocial.new_link_approved', 'psychosocial_assignment', {}, forPatient))).toMatch(/^Admin2 User approved a new screening link/);
    expect(sentence(log('psychosocial.new_link_declined', 'psychosocial_assignment', {}, forPatient))).toMatch(/^Admin2 User declined a new screening link/);
  });

  it('shows only the new values of a clinic settings change, never the logo data', () => {
    const line = describeAudit(log('update', 'clinic', { phone: '9876543210', branding_logo_url: 'data:image/png;base64,AAAA' }));
    expect(line.changes).toEqual([
      { label: 'Phone', after: '9876543210' },
      { label: 'Clinic logo', after: 'new image' },
    ]);
  });

  it('says how many leads were exported and with which search', () => {
    const line = describeAudit(log('export', 'lead', { row_count: 12, filters: { search: 'knee' } }));
    expect(line.action).toBe('exported 12 leads');
    expect(line.changes).toEqual([{ label: 'Filter', after: 'Search: knee' }]);
    const one = describeAudit(log('export', 'lead', { row_count: 1, filters: {} }));
    expect(one.action).toBe('exported 1 lead');
    expect(one.changes).toEqual([{ label: 'Filter', after: 'None' }]);
  });

  it('names every filter a lead export used, never a raw id', () => {
    const line = describeAudit(
      log('export', 'lead', {
        row_count: 2,
        filters: { search: 'knee', stage: 'qualified', source: 'social_media', assigned_to: ID, start_date: '2026-12-01', end_date: '2026-12-05' },
      }),
    );
    expect(line.changes).toEqual([
      {
        label: 'Filter',
        after: 'Search: knee, Stage: Qualified, Source: Social media, Assigned to: a team member, Created from: 1 Dec 2026, Created up to: 5 Dec 2026',
      },
    ]);
    expect(JSON.stringify(line)).not.toContain(ID);
  });

  it('shows time in IST, with the year only when it differs', () => {
    const now = new Date('2026-12-20T00:00:00Z');
    expect(auditTime('2026-12-03T08:10:00Z', now)).toBe('3 Dec, 1:40 pm');
    expect(auditTime('2026-12-03T08:10:00', now)).toBe('3 Dec, 1:40 pm');
    expect(auditTime('2025-12-31T20:00:00+00:00', now)).toBe('1 Jan, 1:30 am');
    expect(auditTime('2025-03-01T08:10:00Z', now)).toBe('1 Mar 2025, 1:40 pm');
  });

  it('formats money, percentages and code words, and leaves free text alone', () => {
    expect(plainValue('total_amount', '1500')).toBe('₹1,500.00');
    expect(plainValue('discount_percent', '25.00')).toBe('25%');
    expect(plainValue('stage', 'new')).toBe('New');
    expect(plainValue('notes', 'knee_pain follow up')).toBe('knee_pain follow up');
    expect(plainValue('notes', '')).toBe('empty');
  });

  it('describes assistant tool executions in plain language without leaking request ids', () => {
    const byUnderscore = describeAudit(log('aether_tool_execution', 'assistant_tool', {
      tool_key: 'pubmed',
      outcome: 'success',
      request_id: ID,
    }));
    expect(byUnderscore.heading).toBe('Assistant activity');
    expect(byUnderscore.action).toBe('used the assistant: Research lookup');
    expect(byUnderscore.changes).toEqual([
      { label: 'Task', after: 'Research lookup' },
      { label: 'Result', after: 'Completed' },
    ]);
    expect(JSON.stringify(byUnderscore)).not.toMatch(UUID);

    const byBackendAction = describeAudit(log('aether.tool_execution', 'assistant_tool', {
      tool_key: 'appointments',
      outcome: 'refused',
      request_id: ID,
    }));
    expect(byBackendAction.heading).toBe('Assistant activity');
    expect(byBackendAction.action).toBe('used the assistant: Appointments overview');
    expect(byBackendAction.changes).toEqual([
      { label: 'Task', after: 'Appointments overview' },
      { label: 'Result', after: 'Declined' },
    ]);
    expect(JSON.stringify(byBackendAction)).not.toMatch(UUID);

    const unknown = describeAudit(log('aether_tool_execution', 'assistant_tool', {
      tool_key: 'internal_secret_tool',
      outcome: `provider_timeout ${ID}`,
      request_id: ID,
    }));
    expect(unknown.heading).toBe('Assistant activity');
    expect(unknown.action).toBe('used the assistant');
    expect(unknown.changes).toEqual([
      { label: 'Result', after: 'Recorded' },
    ]);
    expect(JSON.stringify(unknown)).not.toMatch(UUID);
    expect(JSON.stringify(unknown)).not.toMatch(/internal_secret_tool|provider_timeout/i);

    const prototypeKey = describeAudit(log('aether_tool_execution', 'assistant_tool', {
      tool_key: 'constructor',
      outcome: 'toString',
      request_id: ID,
    }));
    expect(prototypeKey.changes).toEqual([
      { label: 'Result', after: 'Recorded' },
    ]);

    const malformed = describeAudit(log('aether_tool_execution', 'assistant_tool', {
      tool_key: { nested: ID },
      outcome: 503,
      request_id: ID,
    }));
    expect(malformed.heading).toBe('Assistant activity');
    expect(malformed.action).toBe('used the assistant');
    expect(malformed.changes).toEqual([]);
    expect(JSON.stringify(malformed)).not.toMatch(UUID);

    const missing = describeAudit(log('aether_tool_execution', 'assistant_tool'));
    expect(missing.action).toBe('used the assistant');
    expect(missing.changes).toEqual([]);
  });
});
