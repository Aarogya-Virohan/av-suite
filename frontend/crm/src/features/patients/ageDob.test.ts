import { describe, expect, it } from 'vitest';
import { AGE_OR_DOB_REQUIRED, ageDobBody, ageDobError, isAgeDobMissingMessage } from './ageDob';
import { AGE_OR_DOB_MISSING, patientFormSchema } from '../../lib/schemas';
import { clinicToday } from '../../lib/datetime';

const today = new Date('2026-11-30T00:00:00');

describe('ageDobError (CRM batch 2)', () => {
  it('needs the age or the date of birth', () => {
    expect(ageDobError('', '', today)).toBe(AGE_OR_DOB_REQUIRED);
    expect(ageDobError('  ', ' ', today)).toBe(AGE_OR_DOB_REQUIRED);
  });
  it('accepts either one alone, or both', () => {
    expect(ageDobError('34', '', today)).toBeNull();
    expect(ageDobError('0', '', today)).toBeNull();
    expect(ageDobError('', '1990-05-04', today)).toBeNull();
    expect(ageDobError('36', '1990-05-04', today)).toBeNull();
  });
  it('rejects an impossible age', () => {
    expect(ageDobError('131', '', today)).not.toBeNull();
    expect(ageDobError('-3', '', today)).not.toBeNull();
    expect(ageDobError('3.5', '', today)).not.toBeNull();
    expect(ageDobError('abc', '', today)).not.toBeNull();
  });
  it('rejects a date of birth in the future or far in the past', () => {
    expect(ageDobError('', '2027-01-01', today)).toBe('Date of birth cannot be in the future.');
    expect(ageDobError('', '1880-01-01', today)).toBe('Date of birth is not valid.');
  });
});

describe('ageDobBody', () => {
  it('sends only what was typed', () => {
    expect(ageDobBody('34', '')).toEqual({ age: 34 });
    expect(ageDobBody('', '1990-05-04')).toEqual({ date_of_birth: '1990-05-04' });
    expect(ageDobBody('36', '1990-05-04')).toEqual({ age: 36, date_of_birth: '1990-05-04' });
  });
});

describe('isAgeDobMissingMessage', () => {
  it('recognises the server message', () => {
    expect(isAgeDobMissingMessage('Age or date of birth is required')).toBe(true);
    expect(isAgeDobMissingMessage('Something else')).toBe(false);
    expect(isAgeDobMissingMessage(undefined)).toBe(false);
  });
});

describe('date of birth "today" is India\'s date', () => {
  it('accepts today between midnight and 05:30 IST, and refuses tomorrow', () => {
    for (const at of ['2026-12-02T18:30:00Z', '2026-12-02T21:00:00Z', '2026-12-02T23:59:59Z']) {
      expect(clinicToday(new Date(at))).toBe('2026-12-03');
      expect(ageDobError('', '2026-12-03', new Date(at))).toBeNull();
      expect(ageDobError('', '2026-12-04', new Date(at))).toBe('Date of birth cannot be in the future.');
    }
    expect(ageDobError('', '2026-12-03', new Date('2026-12-02T18:29:59Z'))).not.toBeNull();
  });
});

describe('add and edit patient form follows the server rule', () => {
  const base = {
    first_name: 'Neha', last_name: 'Gupta', phone: '9876543210', gender: null,
    chief_complaint: 'Knee pain', referral_source: null, status: 'active' as const,
  };
  const issues = (age: string, date_of_birth: string) => {
    const result = patientFormSchema.safeParse({ ...base, age, date_of_birth });
    return result.success ? [] : result.error.issues.map((i) => `${i.path.join('.')}: ${i.message}`);
  };
  it('reports the missing pair once', () => {
    expect(issues('', '')).toEqual([`age: ${AGE_OR_DOB_MISSING}`]);
  });
  it('accepts either one', () => {
    expect(issues('42', '')).toEqual([]);
    expect(issues('', '1990-05-04')).toEqual([]);
  });
  it('refuses a future or too old date of birth, also when the age is fine', () => {
    expect(issues('', '2999-01-01')).toEqual(['date_of_birth: Date of birth cannot be in the future.']);
    expect(issues('42', '1800-01-01')).toEqual(['date_of_birth: Date of birth is not valid.']);
  });
});
