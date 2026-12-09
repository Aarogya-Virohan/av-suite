import { describe, expect, it } from 'vitest';
import {
  AGE_DOB_MISMATCH,
  AGE_OR_DOB_REQUIRED,
  ageDobBody,
  ageDobErrors,
  ageFieldFor,
  ageFromDob,
  clinicToday,
  currentAge,
  dobMatchesAge,
  hasAgeDobError,
} from './age-dob';

const today = new Date('2026-12-09T06:30:00Z');

describe('age or date of birth for a new patient (same rule as the API)', () => {
  it('needs at least one of the two', () => {
    expect(ageDobErrors('', '', today)).toEqual({ missing: AGE_OR_DOB_REQUIRED });
  });

  it('accepts either one, or both when they agree', () => {
    for (const [age, dob] of [['42', ''], ['', '1984-02-29'], ['0', ''], ['130', ''], ['42', '1984-02-29']]) {
      expect(hasAgeDobError(ageDobErrors(age, dob, today))).toBe(false);
    }
  });

  it('refuses an age outside 0 to 130 or not a whole number, and a bad date of birth', () => {
    for (const age of ['131', '-1', '4.5', 'abc']) expect(ageDobErrors(age, '', today).age).toBeTruthy();
    expect(ageDobErrors('', '2026-12-10', today).dob).toBe('Date of birth cannot be in the future.');
    expect(ageDobErrors('', '1895-12-31', today).dob).toBe('Date of birth is not valid.');
  });

  it('takes today from India', () => {
    expect(clinicToday(new Date('2026-12-02T18:29:59Z'))).toBe('2026-12-02');
    expect(clinicToday(new Date('2026-12-02T18:30:00Z'))).toBe('2026-12-03');
  });

  it('sends only what was filled in', () => {
    expect(ageDobBody('34', '')).toEqual({ age: 34 });
    expect(ageDobBody('', '1990-05-01')).toEqual({ date_of_birth: '1990-05-01' });
  });
});

describe('age and date of birth must agree (L-FORM issue 8)', () => {
  it('uses the message that was asked for', () => {
    expect(AGE_DOB_MISMATCH).toBe('Age and date of birth do not match.');
  });

  it('works out the age and shows one age everywhere', () => {
    expect(ageFromDob('2021-01-01', today)).toBe(5);
    expect(ageFromDob('2006-12-10', today)).toBe(19);
    expect(ageFromDob('2999-01-01', today)).toBeNull();
    expect(currentAge(19, '2021-01-01', today)).toBe(5);
    expect(currentAge('34', '', today)).toBe(34);
    expect(currentAge(null, null, today)).toBeNull();
  });

  it('allows a year of difference and no more', () => {
    expect(dobMatchesAge('21', '2006-12-09', today)).toBe(true);
    expect(dobMatchesAge('22', '2006-12-09', today)).toBe(false);
    expect(ageDobErrors('19', '2021-01-01', today).mismatch).toBe(AGE_DOB_MISMATCH);
    expect(hasAgeDobError(ageDobErrors('19', '2006-06-01', today))).toBe(false);
  });

  it('fills the age from a date of birth and otherwise leaves it', () => {
    expect(ageFieldFor('2000-06-15', today)).toBe('26');
    expect(ageFieldFor('', today)).toBeNull();
    expect(ageFieldFor('2999-01-01', today)).toBeNull();
  });
});
