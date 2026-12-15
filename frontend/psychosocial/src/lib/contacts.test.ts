import { describe, expect, it } from 'vitest';
import { INVALID_PHONE_MESSAGE } from './phone';
import { contactLabel, contactProblem, contactReach, toContactInput } from './contacts';

const form = { name: ' Dr Kavita Rao ', role: 'Clinical psychologist', phone: '+91 98765 43210', email: ' ', note: '' };

describe('referral contacts', () => {
  it('labels and reach lines', () => {
    expect(contactLabel('Dr Kavita Rao', 'Clinical psychologist')).toBe('Dr Kavita Rao, Clinical psychologist');
    expect(contactLabel('Dr Kavita Rao', null)).toBe('Dr Kavita Rao');
    expect(contactReach({ phone: '+91 98765 43210', email: 'k@x.in' })).toBe('+91 98765 43210 · k@x.in');
    expect(contactReach({ phone: '+919876543210', email: 'k@x.in' })).toBe('+91 98765 43210 · k@x.in');
    expect(contactReach({ phone: null, email: 'k@x.in' })).toBe('k@x.in');
  });

  it('turns form text into the API body', () => {
    expect(toContactInput(form)).toEqual({
      name: 'Dr Kavita Rao',
      role: 'Clinical psychologist',
      phone: '+91 98765 43210',
      email: null,
      note: null,
    });
  });

  it('checks what the API checks', () => {
    const ok = toContactInput(form);
    expect(contactProblem(ok)).toBeNull();
    expect(contactProblem({ ...ok, name: '' })).toBe('Add a name.');
    expect(contactProblem({ ...ok, phone: null, email: null })).toBe('Add a phone number or an email address.');
    expect(contactProblem({ ...ok, phone: '12345' })).toBe(INVALID_PHONE_MESSAGE);
    expect(contactProblem({ ...ok, phone: '98+7654321' })).toBe(INVALID_PHONE_MESSAGE);
    expect(contactProblem({ ...ok, phone: '+919876543210' })).toBeNull();
    expect(contactProblem({ ...ok, phone: null, email: 'nope' })).toBe('Enter a valid email address.');
    expect(contactProblem({ ...ok, phone: null, email: 'help@clinic.in' })).toBeNull();
  });

  it('shows an old number that cannot be read exactly as stored, never blank', () => {
    expect(contactReach({ phone: '098-76 ext 5', email: null })).toBe('098-76 ext 5');
    expect(contactReach({ phone: '12345', email: 'k@x.in' })).toBe('12345 · k@x.in');
  });
});
