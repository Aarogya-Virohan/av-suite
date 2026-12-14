import { describe, expect, it } from 'vitest';
import nextConfig from '../../next.config';

async function csp(): Promise<Record<string, string>> {
  const rules = await nextConfig.headers!();
  const value = rules[0].headers.find((h) => h.key === 'Content-Security-Policy')!.value;
  return Object.fromEntries(
    value.split(';').map((d) => d.trim()).filter(Boolean).map((d) => {
      const [name, ...rest] = d.split(/\s+/);
      return [name, rest.join(' ')];
    }),
  );
}

describe('CSP for document previews (3.12)', () => {
  it('lets the PDF preview frame show a file held in the browser (blob:)', async () => {
    expect((await csp())['frame-src'].split(' ')).toContain('blob:');
  });
  it('keeps everything else as strict as before', async () => {
    const d = await csp();
    expect(d['frame-src']).toBe("'self' https://challenges.cloudflare.com blob:");
    expect(d['frame-ancestors']).toBe("'none'");
    expect(d['default-src']).toBe("'self'");
  });
});
