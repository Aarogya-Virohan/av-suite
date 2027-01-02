import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { InstructionText } from './InstructionText';

const show = (text: string) => renderToStaticMarkup(<InstructionText text={text} />);
const items = (html: string) => [...html.matchAll(/<li>(.*?)<\/li>/g)].map((m) => m[1]);
const paragraph = (html: string) => html.replace(/^<p[^>]*>|<\/p>$/g, '');

describe('instructions as bullets (EL-D-025)', () => {
  it('shows one point as a paragraph', () => {
    const html = show('Lift the leg slowly.');
    expect(html).toMatch(/^<p [^>]*>Lift the leg slowly\.<\/p>$/);
  });

  it.each([
    ['Lie on your back.', 'Lift your hips.'],
    ['Lie on your back.', 'Lift your hips.', 'Hold for a moment.'],
    ['Lie on your back.', 'Lift your hips.', 'Hold for a moment.', 'Lower with control.'],
  ])('shows %s ... as list items', (...points) => {
    const html = show(points.join(' '));
    expect(html).toMatch(/^<ul [^>]*>/);
    expect(items(html)).toEqual(points);
  });

  it('keeps a text with its own list marks, and its lines', () => {
    const text = '- Lie down now.\n- Lift the leg.';
    const html = show(text);
    expect(html).toMatch(/^<p [^>]*class="[^"]*whitespace-pre-line/);
    expect(paragraph(html)).toBe(text);
  });

  it('escapes the text', () => {
    const html = show('Bend <90 degrees & hold. Lower it slowly.');
    expect(items(html)).toEqual(['Bend &lt;90 degrees &amp; hold.', 'Lower it slowly.']);
    expect(paragraph(show('Bend <90 degrees & hold'))).toBe('Bend &lt;90 degrees &amp; hold');
  });

  it('shows nothing for an empty text', () => {
    expect(show('')).toBe('');
  });
});
