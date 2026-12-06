import { describe, expect, it } from 'vitest';
import { formatPersonName } from './person-name';

describe('formatPersonName', () => {
  it('puts the title before the name', () => {
    expect(formatPersonName('Dr.', 'Asha', 'Rao')).toBe('Dr. Asha Rao');
  });

  it('shows the name alone without a title', () => {
    expect(formatPersonName(null, 'Asha', 'Rao')).toBe('Asha Rao');
    expect(formatPersonName(undefined, ' Asha ', '')).toBe('Asha');
  });

  it('does not repeat a title typed in the first name', () => {
    expect(formatPersonName('Dr.', 'Dr. Asha', 'Rao')).toBe('Dr. Asha Rao');
    expect(formatPersonName('Dr.', 'dr', 'Asha Rao')).toBe('dr Asha Rao');
  });

  it('is empty without a name', () => {
    expect(formatPersonName('Dr.', '', null)).toBe('');
  });
});
