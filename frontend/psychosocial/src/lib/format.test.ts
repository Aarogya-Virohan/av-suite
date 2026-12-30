import { expect, it } from 'vitest';
import { formatDate, formatDateTime } from './format';
import { dateText } from './i18n';
import { displayPhone } from './phone';
import { initialsOf } from '@/components/ui/brand';

it('LIVE-E6: dates and times are in the house format and in India time', () => {
  expect(formatDate('2026-12-30T12:30:00Z')).toBe('30 Dec 2026');
  expect(formatDateTime('2026-12-30T12:30:00Z')).toBe('30 Dec 2026, 06:00 PM');
  expect(formatDateTime('2026-12-30T20:00:00Z')).toBe('31 Dec 2026, 01:30 AM');
  expect(formatDate('2026-12-30T20:00:00Z')).toBe('31 Dec 2026');
  // A calendar day (a date of birth) stays the same day.
  expect(formatDate('2021-05-21')).toBe('21 May 2021');
  for (const bad of [null, undefined, '', 'x']) expect(formatDateTime(bad)).toBe('');
});

it('LIVE-E6: the patient keeps the short form', () => {
  expect(dateText('en', '2026-12-30T12:30:00Z', true)).not.toMatch(/2026|PM/);
});

it('LIVE-E6: initials and phone are written like in the CRM', () => {
  expect(initialsOf('Mrs. Sunita Devi')).toBe('SD');
  expect(initialsOf('Dr Asha Rao')).toBe('AR');
  expect(initialsOf('ZZ Test Sunita Devi')).toBe('ZD');
  expect(initialsOf('Msafiri Juma')).toBe('MJ');
  expect(displayPhone('+919000000001')).toBe('+91 90000 00001');
});
