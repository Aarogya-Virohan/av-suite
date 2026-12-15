import { describe, expect, it } from 'vitest';
import { STATUS_WORDS, statusInfo } from './status-labels';

const SESSION = ['pending', 'in_progress', 'completed', 'cancelled'] as const;
const ASSIGNMENT = ['active', 'expired', 'completed', 'cancelled'] as const;
const SENT_LINK = ['pending', 'expired', 'completed', 'cancelled'] as const;

describe('status words', () => {
  it('are the five decided words', () => {
    expect([...STATUS_WORDS]).toEqual(['Waiting for patient', 'Answering', 'Done', 'Link closed', 'Cancelled']);
  });

  it('give every session value exactly one label', () => {
    expect(SESSION.map((v) => statusInfo('session', v).label)).toEqual(['Waiting for patient', 'Answering', 'Done', 'Cancelled']);
  });

  it('give every assignment value exactly one label', () => {
    expect(ASSIGNMENT.map((v) => statusInfo('assignment', v).label)).toEqual(['Waiting for patient', 'Link closed', 'Done', 'Cancelled']);
  });

  it('give every sent-link value exactly one label', () => {
    expect(SENT_LINK.map((v) => statusInfo('sentLink', v).label)).toEqual(['Waiting for patient', 'Link closed', 'Done', 'Cancelled']);
  });

  it('read an unknown status as Link closed', () => {
    expect(statusInfo('sentLink', 'something_new').label).toBe('Link closed');
    expect(statusInfo('session', '').label).toBe('Link closed');
  });

  it('only ever use the five words, and never a banned or raw word', () => {
    const all = [
      ...SESSION.map((v) => statusInfo('session', v)),
      ...ASSIGNMENT.map((v) => statusInfo('assignment', v)),
      ...SENT_LINK.map((v) => statusInfo('sentLink', v)),
    ];
    for (const s of all) {
      expect(STATUS_WORDS).toContain(s.label);
      expect(s.label).not.toMatch(/expired|in_progress|pending|active|danger|risky|warning|denied/i);
    }
  });

  it('agrees across kinds: the same meaning has the same word', () => {
    expect(statusInfo('session', 'pending').label).toBe(statusInfo('sentLink', 'pending').label);
    expect(statusInfo('assignment', 'active').label).toBe(statusInfo('sentLink', 'pending').label);
    expect(statusInfo('assignment', 'expired').label).toBe(statusInfo('sentLink', 'expired').label);
  });
});
