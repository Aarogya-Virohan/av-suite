import { afterAll, describe, expect, it } from 'vitest';
import { clinicDayRange, clinicToday, shiftDay } from '../../lib/datetime';
import { auditQuery } from './filters';

const originalTZ = process.env.TZ;
afterAll(() => {
  process.env.TZ = originalTZ;
});

describe.each(['America/New_York', 'Asia/Kolkata', 'Pacific/Kiritimati', 'UTC'])('device in %s', (zone) => {
  it('an India day runs from 00:00 to the end of 23:59 in India', () => {
    process.env.TZ = zone;
    expect(auditQuery({ when: 'dates', from: '2026-12-03', to: '2026-12-03' })).toEqual({
      start_date: '2026-12-02T18:30:00.000Z',
      end_date: '2026-12-03T18:29:59.999999Z',
    });
    // The two edges of 3 December in India lie inside, their neighbours outside.
    const { start, end } = clinicDayRange('2026-12-03')!;
    expect(new Date('2026-12-03T00:00:00+05:30').toISOString() >= start).toBe(true);
    expect(new Date('2026-12-03T23:59:59+05:30').toISOString() <= end).toBe(true);
    expect(new Date('2026-12-04T00:00:00+05:30').toISOString() > end).toBe(true);
    expect(clinicToday(new Date(start))).toBe('2026-12-03');
  });

  it('last 7 days are today and the six days before, over month ends and clock changes', () => {
    process.env.TZ = zone;
    expect(auditQuery({ when: '7d' }, '2027-03-03').start_date).toBe('2027-02-24T18:30:00.000Z');
    expect(auditQuery({ when: '30d' }, '2027-03-30').start_date).toBe('2027-02-28T18:30:00.000Z');
    expect(shiftDay('2027-03-15', -1)).toBe('2027-03-14');
    expect(shiftDay('2028-03-01', -1)).toBe('2028-02-29');
  });

  it('a side left open or a day that does not exist asks for nothing there', () => {
    process.env.TZ = zone;
    expect(auditQuery({ when: 'dates', from: '2026-12-03' })).toEqual({ start_date: '2026-12-02T18:30:00.000Z' });
    expect(auditQuery({ when: 'dates', from: '2026-02-31', to: '2026-13-01' })).toEqual({});
    expect(auditQuery({ from: '2026-12-03' })).toEqual({});
  });
});
