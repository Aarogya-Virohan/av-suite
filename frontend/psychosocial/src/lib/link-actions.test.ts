import { describe, expect, it } from 'vitest';
import { canSendNewLink } from './link-actions';
import type { Assignment, SentLink } from './types';

const assignment = (status: Assignment['status']) => ({ status }) as Pick<Assignment, 'status'>;
const sent = (status: SentLink['status']) => ({ status }) as Pick<SentLink, 'status'>;

describe('canSendNewLink (one rule, two shapes)', () => {
  it('Assignment: only a raw-active assignment', () => {
    expect(canSendNewLink(assignment('active'))).toBe(true);
    expect(canSendNewLink(assignment('completed'))).toBe(false);
    expect(canSendNewLink(assignment('cancelled'))).toBe(false);
  });

  it('SentLink: pending and expired both mean the assignment is raw-active', () => {
    expect(canSendNewLink(sent('pending'))).toBe(true);
    expect(canSendNewLink(sent('expired'))).toBe(true);
    expect(canSendNewLink(sent('completed'))).toBe(false);
    expect(canSendNewLink(sent('cancelled'))).toBe(false);
  });
});
