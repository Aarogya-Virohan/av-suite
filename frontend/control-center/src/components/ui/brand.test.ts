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
});
