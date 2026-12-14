import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { Button } from './brand';

describe('primary buttons on old browsers', () => {
  it('shared primary Button has a solid green under the gradient', () => {
    // Through the real Button: cn() (tailwind-merge) must keep the solid colour.
    const cls = /class="([^"]*)"/.exec(renderToStaticMarkup(React.createElement(Button, null, 'Sign in')))![1].split(/\s+/);
    expect(cls).toContain('bg-grove');
  });
  it.each(['AssignDrawer', 'ConsentPanel', 'LinkRequests', 'ShareReport'])(
    '%s gradient button has a solid green under the gradient',
    (name) => {
      const src = readFileSync(join(__dirname, '..', 'screening', `${name}.tsx`), 'utf8');
      const lines = src.split('\n').filter((l) => l.includes('bg-gradient-to-b from-[#22895f] to-grove'));
      expect(lines.length).toBeGreaterThan(0);
      for (const l of lines) expect(l).toMatch(/\bbg-grove\b/);
    },
  );
});
