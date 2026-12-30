import { describe, expect, it } from 'vitest';
import { painByDay, painReadings } from './pain';
import { birthDateText, dayKey, dayText, dayTimeText, timeText } from './when';

describe('pain values of sessions and SOAP notes (LIVE-B9)', () => {
  const sessions = [
    { id: 's2', treatment_date: '2026-12-30T05:00:00Z', pain_score: 4 },
    { id: 's1', treatment_date: '2026-12-01T05:00:00Z', pain_score: null },
  ];
  const notes = [
    { id: 'n2', created_at: '2026-12-30T04:00:00Z', finalized: true, form_data: { pain_vas: 3 } },
    { id: 'n1', created_at: '2026-12-10T04:00:00Z', finalized: false, form_data: { pain_vas: 0 } },
    { id: 'old', created_at: '2026-12-02T04:00:00Z', form_data: { pain_vas: '7' } },
    { id: 'none', created_at: '2026-12-02T04:00:00Z' },
  ];

  it('are listed oldest first with their source; zero counts, missing and odd values do not', () => {
    expect(painReadings(sessions, notes).map((r) => [r.id, r.score, r.source])).toEqual([
      ['n1', 0, 'SOAP note, draft'],
      ['n2', 3, 'SOAP note'],
      ['s2', 4, 'Treatment session'],
    ]);
  });

  it('two values on one India day are both shown, not averaged', () => {
    const days = painByDay(painReadings(sessions, notes));
    expect(days.map((d) => [d.day, d.values.map((v) => v.score)])).toEqual([['2026-12-30', [3, 4]], ['2026-12-10', [0]]]);
  });
});

describe('dates and times', () => {
  it('are India time on every device', () => {
    expect(dayTimeText('2026-12-30T18:45:00Z')).toBe('31 Dec 2026, 12:15 AM');
    expect(timeText('2026-12-30T12:30:00Z')).toBe('06:00 PM');
    expect(dayKey('2026-12-30T18:45:00Z')).toBe('2026-12-31');
  });
  it('a date of birth does not move', () => {
    expect(birthDateText('2021-05-21')).toBe('21 May 2021');
    expect(birthDateText('unknown')).toBe('unknown');
    expect(birthDateText(null)).toBe('');
    expect(dayText('nonsense')).toBe('');
  });
});
