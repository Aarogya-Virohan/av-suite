import { describe, expect, it } from 'vitest';
import { AGE_OR_DOB_REQUIRED, ageDobBody, ageDobError, isAgeDobMissingMessage } from './ageDob';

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
