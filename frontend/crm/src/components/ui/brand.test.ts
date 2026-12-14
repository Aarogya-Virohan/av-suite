import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { Button } from './brand';

describe('primary button on old browsers', () => {
  it('has a solid green under the gradient', () => {
    // Through the real Button: cn() (tailwind-merge) must keep the solid colour.
    const cls = /class="([^"]*)"/.exec(renderToStaticMarkup(React.createElement(Button, null, 'Sign in')))![1].split(/\s+/);
    expect(cls).toContain('bg-grove');
    expect(cls).toContain('bg-linear-to-b');
  });
  it('WhatsApp button uses hex colours, not the oklch palette', () => {
    const src = readFileSync(join(__dirname, 'WhatsAppButton.tsx'), 'utf8');
    expect(src).not.toMatch(/emerald-/);
    expect(src).toContain('bg-[#10b981]');
  });
});
