import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ExerciseCard } from './ExerciseCard';
import { ExpandableText } from './ExpandableText';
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

describe('exercise card description on a phone', () => {
  it('shows the description cut to two lines, as a button that can open it', () => {
    const html = card(exercise);
    expect(html).toContain(exercise.instructions);
    expect(html).toMatch(/<button[^>]*aria-expanded="false"[^>]*>/);
    expect(html).toContain('line-clamp-2');
  });

  it('shows the whole description, with no line cut, once opened', () => {
    const html = renderToStaticMarkup(<ExpandableText text={exercise.instructions} defaultExpanded />);
    expect(html).toContain('aria-expanded="true"');
    expect(html).not.toContain('line-clamp-2');
    expect(html.replace(/<span aria-hidden="true"[^>]*>•<\/span>|<[^>]+>/g, '')).toBe(exercise.instructions);
  });

  it('shows no description button when there is no description', () => {
    expect(card({ ...exercise, instructions: '' })).not.toContain('aria-expanded');
  });

  it('keeps the tap area at least 40 px high', () => {
    expect(card(exercise)).toMatch(/aria-expanded="false"[^>]*class="[^"]*min-h-10/);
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
