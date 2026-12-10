import { describe, expect, it } from 'vitest';
import { coverageLine } from './coverage-line';

describe('coverageLine', () => {
  it('shows the line when a group is partly tagged, with thousands separators', () => {
    expect(coverageLine({ tagged: 1656, total: 2797 })).toBe('Tagged for 1,656 of 2,797 exercises');
    expect(coverageLine({ tagged: 7, total: 9 })).toBe('Tagged for 7 of 9 exercises');
  });

  it('hides the line when every exercise is tagged', () => {
    expect(coverageLine({ tagged: 2797, total: 2797 })).toBeNull();
  });

  it('hides the line when there are no exercises', () => {
    expect(coverageLine({ tagged: 0, total: 0 })).toBeNull();
  });

  it('hides the line when the server sent no coverage numbers', () => {
    expect(coverageLine({})).toBeNull();
    expect(coverageLine({ tagged: 3 })).toBeNull();
  });
});
