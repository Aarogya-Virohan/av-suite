import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { blockImageMenu } from './image-menu-guard';

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');

describe('Image menu guard on the review photo', () => {
  it('cancels the context menu event', () => {
    const preventDefault = vi.fn();
    blockImageMenu({ preventDefault });
    expect(preventDefault).toHaveBeenCalledTimes(1);
  });

  it('is attached to the photo area of the landmark review', () => {
    const src = read('../components/review/LandmarkReview.tsx');
    expect(src).toContain('onContextMenu={blockImageMenu}');
    expect(src).toContain('no-image-menu');
  });

  it('has CSS that switches off the touch callout, text selection and image drag', () => {
    const css = read('../app/globals.css');
    const block = css.slice(css.indexOf('.no-image-menu'));
    expect(block).toContain('-webkit-touch-callout: none');
    expect(block).toContain('user-select: none');
    expect(block).toContain('-webkit-user-drag: none');
  });

  it('does not stop pointer events, so zoom and point dragging keep working', () => {
    const css = read('../app/globals.css');
    const block = css.slice(css.indexOf('.no-image-menu'));
    expect(block).not.toContain('pointer-events');
    expect(block).not.toContain('touch-action');
  });
});
