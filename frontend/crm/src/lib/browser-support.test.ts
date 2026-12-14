import { describe, expect, it } from 'vitest';
import { isOutdatedBrowser, OUTDATED_BROWSER_NOTE } from './browser-support';

const css = (ok: boolean) => ({ supports: () => ok });

describe('isOutdatedBrowser', () => {
  it('is true when the browser cannot draw our gradients (Chrome < 111)', () => {
    expect(isOutdatedBrowser(css(false))).toBe(true);
  });
  it('is false on a current browser', () => {
    expect(isOutdatedBrowser(css(true))).toBe(false);
  });
  it('is false when there is no CSS object (server render)', () => {
    expect(isOutdatedBrowser(undefined)).toBe(false);
  });
  it('uses calm copy', () => {
    expect(OUTDATED_BROWSER_NOTE).toBe('For the best experience, please use an updated browser like the latest Chrome.');
  });
});
