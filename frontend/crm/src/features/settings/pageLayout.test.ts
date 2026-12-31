import { describe, expect, it } from 'vitest';
import { emailParts } from './pageLayout';

describe('emailParts', () => {
  it('ends a part after "@" and after ".", and loses nothing', () => {
    expect(emailParts('therapist@physiodemo.in')).toEqual(['therapist@', 'physiodemo.', 'in']);
    for (const email of ['a.b@c.co.in', 'plain', 'a@b', '..@', '']) expect(emailParts(email).join('')).toBe(email);
  });
});
