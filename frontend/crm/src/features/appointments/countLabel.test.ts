import { describe, expect, it } from 'vitest';
import { countLabel } from './listing';

describe('countLabel (LIVE-D3)', () => {
  it('does not count cancelled visits as appointments, but still says they are there', () => {
    expect(countLabel(2, 1)).toBe('1 appointment, 1 cancelled');
    expect(countLabel(1, 1)).toBe('0 appointments, 1 cancelled');
    expect(countLabel(523, 0)).toBe('523 appointments');
    expect(countLabel(1)).toBe('1 appointment'); // an older server sends no number
    expect(countLabel(0)).toBe('0 appointments');
  });
});
