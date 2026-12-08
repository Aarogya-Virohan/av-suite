import { describe, expect, it } from 'vitest';
import {
  INVALID_PHONE_MESSAGE,
  composePhone,
  displayPhone,
  normalizePhone,
  phoneMatchesQuery,
  splitPhone,
  whatsappDigits,
} from './phone';

describe('normalizePhone (same cases as backend/tests/test_phone_normalizer.py)', () => {
  it.each([
    '9876543210',
    '98765 43210',
    '98765-43210',
    '09876543210',
    '0 98765 43210',
    '919876543210',
    '+919876543210',
    '+91 98765 43210',
    '+91-98765-43210',
    '(+91) 98765 43210',
    '00919876543210',
    '  9876543210  ',
  ])('reads %s as +919876543210', (typed) => {
    expect(normalizePhone(typed)).toBe('+919876543210');
  });

  it.each([
    ['+14155552671', '+14155552671'],
    ['+1 415 555 2671', '+14155552671'],
    ['+44 20 7183 8750', '+442071838750'],
    ['+971501234567', '+971501234567'],
    ['+65 8123 4567', '+6581234567'],
  ])('keeps the country code of %s', (typed, expected) => {
    expect(normalizePhone(typed)).toBe(expected);
  });

  it.each(['', '   ', '12345', '0000000000', '1111111111', '98765432', '98765432101', 'abcdefghij', '98765 4321O', '+91 12345', '14416'])(
    'rejects %j',
    (typed) => {
      expect(normalizePhone(typed)).toBeNull();
    },
  );

  it('uses the chosen country for a number without a code', () => {
    expect(normalizePhone('4155552671', 'US')).toBe('+14155552671');
    expect(normalizePhone('9876543210', 'US')).toBeNull();
  });

  it('has the calm message', () => {
    expect(INVALID_PHONE_MESSAGE).toBe('Please enter a valid phone number.');
  });
});

describe('display, whatsapp and search', () => {
  it('shows a readable number and keeps an unreadable one as stored', () => {
    expect(displayPhone('+919876543210')).toBe('+91 98765 43210');
    expect(displayPhone('9876543210')).toBe('+91 98765 43210');
    expect(displayPhone('14416')).toBe('14416');
    expect(displayPhone(null)).toBe('');
  });

  it('wa.me digits are digits only with the country code', () => {
    for (const typed of ['9876543210', '09876543210', '+91 98765 43210', '+919876543210']) {
      expect(whatsappDigits(typed)).toBe('919876543210');
    }
    expect(whatsappDigits('+14155552671')).toBe('14155552671');
    expect(whatsappDigits('12345')).toBeNull();
    expect(whatsappDigits('')).toBeNull();
  });

  it('matches a number typed in any format', () => {
    const stored = '+919876543210';
    for (const q of ['9876543210', '09876543210', '+91 98765 43210', '98765 43210', '98765', '098765', '919876']) {
      expect(phoneMatchesQuery(stored, q)).toBe(true);
    }
    expect(phoneMatchesQuery(stored, '98760')).toBe(false);
    expect(phoneMatchesQuery(stored, 'Anita')).toBe(false);
    expect(phoneMatchesQuery(null, '98765')).toBe(false);
  });
});

describe('split and compose', () => {
  it('round trips a stored number', () => {
    expect(splitPhone('+919876543210')).toEqual({ country: 'IN', national: '9876543210' });
    expect(composePhone('IN', '098765 43210')).toBe('+919876543210');
    expect(composePhone('IN', '98765')).toBe('+9198765');
    expect(composePhone('IN', '')).toBe('');
  });

  it('keeps an old unreadable value as typed, under India', () => {
    expect(splitPhone('call after 5pm')).toEqual({ country: 'IN', national: 'call after 5pm' });
  });

  it('shows a valid number from a country that is not in the list whole', () => {
    expect(splitPhone('+33612345678')).toEqual({ country: 'OTHER', national: '+33612345678' });
  });
});
