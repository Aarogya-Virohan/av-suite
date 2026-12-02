/**
 * D-048: CRM as an installable app (PWA).
 *
 * Pure helpers so the manifest and the service worker paths can be tested for
 * both builds: hub (NEXT_PUBLIC_BASE_PATH=/crm) and standalone (no base path).
 * Colours are the existing brand tokens (--color-midnight, --color-canvas).
 */

export const PWA_THEME_COLOR = '#0b1238';
export const PWA_BACKGROUND_COLOR = '#f6f2ea';

export interface PwaManifest {
  id: string;
  name: string;
  short_name: string;
  description: string;
  start_url: string;
  scope: string;
  display: 'standalone';
  orientation: 'any';
  lang: string;
  theme_color: string;
  background_color: string;
  categories: string[];
  icons: { src: string; sizes: string; type: string; purpose: 'any' | 'maskable' }[];
}

/** "/crm/" for base "/crm", "/" for no base path. */
export function scopeFor(basePath: string): string {
  const base = basePath.replace(/\/+$/, '');
  return `${base}/`;
}

export function buildManifest(basePath: string): PwaManifest {
  const base = basePath.replace(/\/+$/, '');
  const scope = scopeFor(base);
  return {
    // The id is the scope, so the install identity does not change if start_url does.
    id: scope,
    name: 'AV Suite',
    short_name: 'AV Suite',
    description: 'Clinic CRM and clinical tools by Aarogya Virohan',
    start_url: `${base}/dashboard`,
    scope,
    display: 'standalone',
    orientation: 'any',
    lang: 'en-IN',
    theme_color: PWA_THEME_COLOR,
    background_color: PWA_BACKGROUND_COLOR,
    categories: ['medical', 'business'],
    icons: [
      { src: `${base}/pwa/icon-192.png`, sizes: '192x192', type: 'image/png', purpose: 'any' },
      { src: `${base}/pwa/icon-512.png`, sizes: '512x512', type: 'image/png', purpose: 'any' },
      { src: `${base}/pwa/icon-maskable-512.png`, sizes: '512x512', type: 'image/png', purpose: 'maskable' },
    ],
  };
}
