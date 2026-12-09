import { describe, expect, it } from 'vitest';
import { ANSWERS_TITLE, answersMessage } from './answers-access';

describe('answersMessage', () => {
  it('tells an admin or therapist who to ask', () => {
    expect(answersMessage('admin')).toBe('Ask your admin to turn on See screening answers.');
    expect(answersMessage('therapist')).toBe('Ask your admin to turn on See screening answers.');
    expect(answersMessage(undefined)).toBe('Ask your admin to turn on See screening answers.');
  });

  it('never promises front desk an option that does not exist for them', () => {
    expect(answersMessage('front_desk')).toBe('Screening answers are shown to treating providers.');
  });

  it('stays calm: no alarming words, ids or codes', () => {
    const all = [ANSWERS_TITLE, answersMessage('admin'), answersMessage('front_desk')].join(' ');
    expect(all).not.toMatch(/risk|danger|warning|fatal|denied|expired|screening\.view|restricted|403/i);
  });
});
