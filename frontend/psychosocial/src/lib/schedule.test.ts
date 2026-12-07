import { describe, expect, it } from 'vitest';
import { addMonths, gapDays, intervalWords, monthChoices, REPEAT_OPTIONS, repeatDateProblem, scheduleStatus, todayIso } from './schedule';
import type { Schedule } from './types';

const base: Schedule = {
  id: 's1',
  patient_id: 'p1',
  instrument_id: 'phq9',
  short_name: 'PHQ-9',
  interval_days: 28,
  state: 'due',
  next_due_at: '2026-10-01T06:00:00Z',
  last_completed_at: null,
  created_at: '2026-09-01T06:00:00Z',
  created_by_name: 'Arjun Mehta',
};

describe('schedule words', () => {
  it('reads the interval', () => {
    expect(intervalWords(7)).toBe('every week');
    expect(intervalWords(28)).toBe('every 4 weeks');
    expect(intervalWords(10)).toBe('every 10 days');
  });

  it('describes each state', () => {
    expect(scheduleStatus(base)).toMatch(/^Due since \d/);
    expect(scheduleStatus({ ...base, state: 'upcoming' })).toMatch(/^Next due \d/);
    expect(scheduleStatus({ ...base, state: 'waiting', next_due_at: null })).toBe('Link sent, waiting for the patient');
    expect(scheduleStatus({ ...base, state: 'consent_withdrawn', next_due_at: null })).toBe(
      'Paused: the patient withdrew consent',
    );
    expect(scheduleStatus({ ...base, state: 'retired', next_due_at: null })).toBe(
      'No longer sent. Stop this repeat; past results stay on record.',
    );
  });

  it('offers only intervals the API accepts (1 to 52 weeks)', () => {
    for (const o of REPEAT_OPTIONS) {
      if (o.weeks !== null) expect(o.weeks >= 1 && o.weeks <= 52).toBe(true);
    }
    expect(REPEAT_OPTIONS[0].weeks).toBeNull();
  });
});

describe('repeat from a picked date', () => {
  const today = '2027-01-15';

  it('reads long intervals as months', () => {
    expect(intervalWords(182)).toBe('every 6 months');
    expect(intervalWords(181)).toBe('every 6 months');
    expect(intervalWords(364)).toBe('every 12 months');
    expect(intervalWords(56)).toBe('every 8 weeks');
    expect(intervalWords(84)).toBe('every 12 weeks');
  });

  it('offers the three quick choices', () => {
    expect(REPEAT_OPTIONS.map((o) => o.weeks)).toEqual([null, 2, 4, 26]);
  });

  it('takes today from the Indian calendar', () => {
    expect(todayIso(new Date('2027-01-14T19:00:00Z'))).toBe('2027-01-15');
  });

  it('lists the next 12 months, so July can be picked in January', () => {
    const months = monthChoices(today);
    expect(months).toHaveLength(12);
    expect(months[5]).toEqual({ value: '2027-07-15', label: 'Jul 2027' });
    expect(months[11].value).toBe('2028-01-15');
    expect(monthChoices('2027-01-31')[0].value).toBe('2027-02-28');
    expect(addMonths('2027-12-31', 2)).toBe('2028-02-29');
  });

  it('accepts only a future date within 12 months', () => {
    expect(repeatDateProblem('', today)).toBe('Please choose a date.');
    expect(repeatDateProblem(today, today)).toBe('Please choose a date after today.');
    expect(repeatDateProblem('2027-01-16', today)).toBeNull();
    expect(repeatDateProblem('2028-01-15', today)).toBeNull();
    expect(repeatDateProblem('2028-01-16', today)).toBe('Please choose a date within the next 12 months.');
  });

  it('keeps the later gap between 1 and 52 weeks, like the server', () => {
    expect(gapDays('2027-01-16', today)).toBe(7);
    expect(gapDays('2027-02-12', today)).toBe(28);
    expect(gapDays('2028-01-15', today)).toBe(364);
  });
});
