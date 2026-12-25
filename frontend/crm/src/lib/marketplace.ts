/**
 * The marketplace address without a slash at the end, or null when it is not
 * set or not usable. Null switches off everything that needs the marketplace:
 * the payment banner, the tool prices request and every link to it.
 */
export function marketplaceUrl(): string | null {
  // Literal read so Next inlines it at build time.
  const raw = (process.env.NEXT_PUBLIC_MARKETPLACE_URL || '').trim();
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  const allowed = url.protocol === 'https:' || (url.protocol === 'http:' && url.hostname === 'localhost');
  // Paths are added behind the address, so nothing may follow its own path.
  if (!allowed || url.search || url.hash || url.username || url.password) return null;
  return `${url.origin}${url.pathname}`.replace(/\/+$/, '');
}
