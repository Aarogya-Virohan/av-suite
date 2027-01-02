import { describe, expect, it } from 'vitest';
import type { AuditLog } from '../../types/api';
import { describeAudit } from './describe';

const ID = '4f0c2f6e-9a4b-4f55-9d6e-1b1f3a2c7d10';
const row = (action: string, details: Record<string, unknown>, record: string | null = 'Back care') =>
  describeAudit({
    id: ID, clinic_id: ID, user_id: ID, entity_id: ID, action, entity_type: 'package', details,
    created_at: '2026-12-03T08:10:00Z', context: { actor: 'Asha Rao', names: {}, record },
  } as unknown as AuditLog);

describe('package price history in the audit log', () => {
  it('says who changed which package, with the old and the new values', () => {
    const line = row('update', { name: 'Back care', changes: { price: ['5000.00', '4500.00'], validity_days: [60, 90], total_sessions: [10, 12], status: ['active', 'inactive'] } });
    expect(`${line.actor} ${line.action}`).toBe('Asha Rao edited package "Back care"');
    expect(line.changes).toEqual([
      { label: 'Price', before: '₹5,000.00', after: '₹4,500.00' },
      { label: 'Valid for (days)', before: '60', after: '90' },
      { label: 'Sessions', before: '10', after: '12' },
      { label: 'Offered on new invoices', before: 'Yes', after: 'No' },
    ]);
  });

  it('shows the values of an added and of a deleted package', () => {
    const values = { name: 'Back care', total_sessions: 10, price: '0.00', validity_days: 60, status: 'active' };
    const facts = [{ label: 'Sessions', after: '10' }, { label: 'Price', after: '₹0.00' }, { label: 'Valid for (days)', after: '60' }];
    expect(row('create', values)).toMatchObject({ action: 'added package "Back care"', changes: facts });
    expect(row('delete', values)).toMatchObject({ action: 'deleted package "Back care"', changes: facts });
  });

  it('stays readable when details or the name are missing', () => {
    expect(row('update', {}, null)).toMatchObject({ action: 'edited a package', changes: [] });
    expect(row('delete', {}, null)).toMatchObject({ action: 'deleted a package', changes: [] });
  });
});
