import { describe, expect, it } from 'vitest';
import { passwordTooLong } from './password';

describe('passwordTooLong', () => {
  it('allows exactly 72 bytes and rejects 73', () => {
    expect(passwordTooLong('a'.repeat(72))).toBe(false);
    expect(passwordTooLong('a'.repeat(73))).toBe(true);
  });
  it('counts UTF-8 bytes, not characters', () => {
    expect(passwordTooLong('क'.repeat(24))).toBe(false); // 72 bytes
    expect(passwordTooLong('क'.repeat(25))).toBe(true); // 75 bytes
  });
});

import { PASSWORD_MIN_LENGTH, passwordAcceptable, passwordHints } from './password';

describe('passwordHints (D-045)', () => {
  const ctx = { email: 'Asha.Rao@Example.com', current: 'Temp-Pass-1234' };

  it('wants 10 characters', () => {
    expect(PASSWORD_MIN_LENGTH).toBe(10);
    expect(passwordAcceptable('abcdefghi', ctx)).toBe(false);
    expect(passwordAcceptable('abcdefghij', ctx)).toBe(true);
  });

  it('refuses the email (any case) and the temporary or current password', () => {
    expect(passwordAcceptable('asha.rao@example.com', ctx)).toBe(false);
    expect(passwordAcceptable('ASHA.RAO@EXAMPLE.COM', ctx)).toBe(false);
    expect(passwordAcceptable('Temp-Pass-1234', ctx)).toBe(false);
    expect(passwordAcceptable('Temp-Pass-12345', ctx)).toBe(true);
  });

  it('keeps the 72-byte limit and never accepts an empty value', () => {
    expect(passwordAcceptable('a'.repeat(73), ctx)).toBe(false);
    expect(passwordHints('a'.repeat(73), ctx).some((h) => h.id === 'bytes' && !h.ok)).toBe(true);
    expect(passwordAcceptable('', {})).toBe(false);
  });
});
