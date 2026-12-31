import { describe, expect, it } from 'vitest';

import { PHOTO_INTRO, PHOTO_INTRO_NO_CAMERA } from './camera-support';

// PO-04: a computer must not be called a phone, and must be told where to go on.
describe('words under Photographs', () => {
  it('a computer is not called a phone', () => {
    expect(PHOTO_INTRO_NO_CAMERA).not.toMatch(/this phone/);
    expect(PHOTO_INTRO_NO_CAMERA).toMatch(/phone or tablet/);
  });
  it('a phone or tablet still hears about the tilt', () => {
    expect(PHOTO_INTRO).toMatch(/tilted and corrects/);
  });
});
