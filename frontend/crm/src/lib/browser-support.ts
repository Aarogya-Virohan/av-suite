/**
 * Old browsers (Chrome < 111, e.g. Chrome 109 on Windows 7) cannot draw the
 * gradients our buttons use. Buttons keep a solid colour underneath, and the
 * login page shows a short note on these browsers.
 */
export const OUTDATED_BROWSER_NOTE = 'For the best experience, please use an updated browser like the latest Chrome.';

type CssLike = { supports: (property: string, value: string) => boolean };

export function isOutdatedBrowser(css: CssLike | undefined = globalThis.CSS): boolean {
  if (!css || typeof css.supports !== 'function') return false;
  return !css.supports('background-image', 'linear-gradient(in oklab, red, blue)');
}
