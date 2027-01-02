import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ExerciseCard } from './ExerciseCard';
import type { Exercise } from '@/types/exercise';

const exercise: Exercise = {
  id: 'e1',
  name: 'Bridge',
  bodyPart: 'Hip',
  condition: '',
  instructions: 'Lie on your back with knees bent. Lift your hips slowly, hold, then lower back down with control.',
  sets: 1,
  reps: 10,
  hold: 0,
  frequency: 'Daily',
  isFree: true,
};

const card = (e: Exercise) =>
  renderToStaticMarkup(<ExerciseCard exercise={e} isAdded={false} onAdd={() => {}} />);

describe('exercise card instructions', () => {
  it('shows every sentence as its own list item', () => {
    const html = card(exercise);
    expect(html).toContain('<li>Lie on your back with knees bent.</li>');
    expect(html).toContain('<li>Lift your hips slowly, hold, then lower back down with control.</li>');
  });

  it('cuts no line and needs no tap', () => {
    const html = card(exercise);
    expect(html).not.toContain('line-clamp');
    expect(html).not.toContain('aria-expanded');
  });

  it('shows nothing when there are no instructions', () => {
    expect(card({ ...exercise, instructions: '' })).not.toMatch(/<(ul|li|p)\b/);
  });
});

describe('an exercise the therapist does', () => {
  it('has the normal Add button and a calm label', () => {
    const html = card({ ...exercise, rxMode: 'BLOCKED' });
    expect(html).toContain('aria-label="Add Bridge"');
    expect(html).toContain('Therapist only');
    expect(html).toContain('Done by the therapist in the clinic.');
    expect(html).not.toContain('Not for home');
    expect(html).not.toContain('danger');
  });
});
