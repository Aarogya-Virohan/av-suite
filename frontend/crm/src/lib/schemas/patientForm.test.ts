import { describe, expect, it } from 'vitest';
import { leadFormSchema, patientFormSchema, toPatientPayload, MAX_PATIENT_AGE } from './index';

const base = {
  first_name: 'Rajesh',
  last_name: 'Kumar',
  date_of_birth: '',
  age: '',
  phone: '9876543210',
  gender: null,
  chief_complaint: 'Lower back pain',
  referral_source: null,
  status: 'active' as const,
};

function messages(values: Record<string, unknown>) {
  const result = patientFormSchema.safeParse(values);
  return result.success ? [] : result.error.issues.map((i) => `${i.path.join('.')}: ${i.message}`);
}

describe('patient form: age or date of birth is required', () => {
  it('rejects a patient with neither age nor date of birth', () => {
    expect(messages(base)).toEqual(['age: Enter the age or the date of birth']);
    expect(messages({ ...base, age: '   ', date_of_birth: null })).toEqual(['age: Enter the age or the date of birth']);
  });

  it('accepts an age alone, a date of birth alone, or both', () => {
    expect(messages({ ...base, age: '42' })).toEqual([]);
    expect(messages({ ...base, date_of_birth: '1984-02-01' })).toEqual([]);
    expect(messages({ ...base, age: '42', date_of_birth: '1984-02-01' })).toEqual([]);
    expect(messages({ ...base, age: '0' })).toEqual([]);
  });

  it('rejects ages that are not whole numbers from 0 to 130', () => {
    for (const bad of ['-1', '4.5', 'abc', String(MAX_PATIENT_AGE + 1), '1e2']) {
      expect(messages({ ...base, age: bad })).toEqual([`age: Age must be a whole number from 0 to ${MAX_PATIENT_AGE}`]);
    }
    expect(messages({ ...base, age: String(MAX_PATIENT_AGE) })).toEqual([]);
  });

  it('keeps the other required fields required', () => {
    expect(messages({ ...base, age: '30', first_name: '' })).toEqual(['first_name: First name is required']);
  });
});

describe('toPatientPayload', () => {
  it('sends age as a number and blanks as null', () => {
    const payload = toPatientPayload({ ...base, age: ' 42 ' });
    expect(payload.age).toBe(42);
    expect(payload.date_of_birth).toBeNull();
  });

  it('sends a null age when only the date of birth is filled', () => {
    const payload = toPatientPayload({ ...base, date_of_birth: '1984-02-01' });
    expect(payload.age).toBeNull();
    expect(payload.date_of_birth).toBe('1984-02-01');
  });
});

describe('patient and lead form: one phone rule', () => {
  const withAge = { ...base, age: '42' };

  it.each(['9876543210', '098765 43210', '+91 98765 43210', '+44 20 7183 8750'])('accepts %s', (phone) => {
    expect(messages({ ...withAge, phone })).toEqual([]);
  });

  it.each(['', '12345', '98765 4321O', '+91 12345'])('rejects %j with the calm message', (phone) => {
    expect(messages({ ...withAge, phone })).toEqual(['phone: Please enter a valid phone number.']);
  });

  it('sends the number as E.164', () => {
    expect(toPatientPayload({ ...withAge, phone: '098765 43210' } as never).phone).toBe('+919876543210');
  });

  it('lead form uses the same rule', () => {
    const lead = { name: 'Amit', phone: '12345', email: '', source: '', stage: 'new', assigned_to: null, notes: '' };
    const result = leadFormSchema.safeParse(lead);
    expect(result.success ? [] : result.error.issues.map((i) => i.message)).toEqual(['Please enter a valid phone number.']);
    expect(leadFormSchema.safeParse({ ...lead, phone: '09876543210' }).success).toBe(true);
  });
});
