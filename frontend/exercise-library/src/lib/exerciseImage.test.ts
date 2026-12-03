import { describe, expect, it } from 'vitest';
import { pictureCandidates } from './exerciseImage';

const both = { images: { male: 'M', female: 'F' }, imageUrl: 'V' };

describe('pictureCandidates', () => {
  it('puts the patient gender first, then the other, then the old link', () => {
    expect(pictureCandidates(both, 'female')).toEqual(['F', 'M', 'V']);
    expect(pictureCandidates(both, 'male')).toEqual(['M', 'F', 'V']);
  });

  it('shows male first with no patient, other or empty gender', () => {
    for (const gender of [undefined, null, 'other'] as const) {
      expect(pictureCandidates(both, gender)[0]).toBe('M');
    }
  });

  it('falls back when a picture is missing', () => {
    expect(pictureCandidates({ images: { male: 'M' }, imageUrl: '' }, 'female')).toEqual(['M']);
    expect(pictureCandidates({ imageUrl: 'V' }, 'female')).toEqual(['V']);
    expect(pictureCandidates({ images: {}, imageUrl: '' }, 'male')).toEqual([]);
  });
});
