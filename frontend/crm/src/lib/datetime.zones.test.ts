import { afterAll, afterEach, describe, expect, it, vi } from 'vitest';
import { appointmentDayLabel } from '../features/appointments/listing';
import { monthlyLeadCounts } from '../features/leads/report';
import { clinicTime, clinicToday, localDateTimeInputToISO, localToday, toLocalDateTimeInput } from './datetime';

// BT-B10: a clinic in India opens the CRM on a device set to another zone.
const originalTZ = process.env.TZ;
afterEach(() => vi.useRealTimers());
afterAll(() => {
  process.env.TZ = originalTZ;
});

describe.each(['America/New_York', 'Asia/Kolkata', 'Asia/Tokyo', 'Pacific/Kiritimati', 'Pacific/Pago_Pago', 'Asia/Kathmandu', 'UTC'])(
  'device in %s',
  (zone) => {
    const inZone = <T,>(run: () => T): T => {
      process.env.TZ = zone;
      return run();
    };

    it('books 10:00 as 10:00 in India and shows it again as typed', () =>
      inZone(() => {
        expect(localDateTimeInputToISO('2027-03-05T10:00')).toBe('2027-03-05T04:30:00.000Z');
        expect(localDateTimeInputToISO('2027-03-14T02:30')).toBe('2027-03-13T21:00:00.000Z'); // missing hour in New York
        expect(toLocalDateTimeInput('2027-03-05T04:30:00Z')).toBe('2027-03-05T10:00');
        expect(clinicTime('2027-03-05T12:30:00Z')).toBe('06:00 PM');
        expect(clinicTime('2027-03-04T18:35:00Z')).toBe('12:05 AM');
        expect(clinicTime('2027-03-05T06:30:00Z')).toBe('12:00 PM');
      }));

    it('today is the day in India, also when the device is at its own midnight', () =>
      inZone(() => {
        vi.useFakeTimers();
        for (const now of ['2026-12-29T18:29:59Z', '2026-12-29T18:30:00Z', '2026-12-30T05:00:00Z', '2026-12-29T15:00:00Z', '2026-12-30T00:00:00Z']) {
          vi.setSystemTime(new Date(now));
          const india = now < '2026-12-29T18:30:00Z' ? '2026-12-29' : '2026-12-30';
          expect(localToday()).toBe(india);
          expect(clinicToday()).toBe(india);
          expect(toLocalDateTimeInput().slice(0, 10)).toBe(india);
        }
      }));

    it('a picked calendar day stays that day', () =>
      inZone(() => {
        for (let day = 1; day <= 365; day += 1) {
          const picked = new Date(2027, 0, day);
          const expected = new Date(Date.UTC(2027, 0, day)).toISOString().slice(0, 10);
          expect(localToday(picked)).toBe(expected);
        }
      }));

    it('puts a lead of 1 December in India under December', () =>
      inZone(() => {
        const lead = { created_at: '2026-11-30T19:30:00.123Z', stage: 'new' } as never;
        const rows = monthlyLeadCounts([lead], 3, new Date('2026-12-15T06:00:00Z'));
        expect(rows.map((r) => [r.key, r.total])).toEqual([['2026-12', 1], ['2026-11', 0], ['2026-10', 0]]);
      }));

    it('labels a visit with its India day', () =>
      inZone(() => {
        const now = new Date('2026-12-15T06:00:00Z');
        expect(appointmentDayLabel('2026-12-01T19:00:00Z', now)).toBe('2 Dec');
        expect(appointmentDayLabel('2026-12-31T19:00:00Z', now)).toBe('1 Jan 2027');
      }));
  },
);
