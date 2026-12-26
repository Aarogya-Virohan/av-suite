import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ExpandableText } from './ExpandableText';

const show = (text: string, open: boolean) =>
  renderToStaticMarkup(<ExpandableText text={text} defaultExpanded={open} />);
const inside = (html: string) => html.replace(/^<button[^>]*>|<\/button>$/g, '');

describe('instructions as bullets (EL-D-024)', () => {
  const two = 'Bend <90 degrees & hold. Lower it slowly.';

  it('stays plain text while folded', () => {
    expect(inside(show(two, false))).toBe('Bend &lt;90 degrees &amp; hold. Lower it slowly.');
  });

  it('shows one block per point once open, with a hidden bullet and a space between', () => {
    const html = show(two, true);
    expect(html.match(/<span aria-hidden="true"[^>]*>•<\/span>/g)).toHaveLength(2);
    expect(html).toContain('hold.</span> <span');
    expect(html).toContain('Bend &lt;90 degrees &amp; hold.');
    expect(html).not.toMatch(/<(ul|li|div|p)\b/); // not allowed inside a button
  });

  it.each(['Lift the leg slowly.', '- Lie down now.\n- Lift the leg.'])('leaves %j as it is', (text) => {
    expect(inside(show(text, true))).toBe(text);
  });
});
