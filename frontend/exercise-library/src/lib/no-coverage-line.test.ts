// @vitest-environment node
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

// Onkar 10 Dec: the "Tagged for X of Y exercises" line under the filter
// groups is gone for good. This guards against it coming back.
const src = path.resolve(__dirname, '..');

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) return sourceFiles(full);
    return /\.tsx?$/.test(e.name) && !/\.test\./.test(e.name) ? [full] : [];
  });
}

describe('filter panel has no coverage line', () => {
  it('no app or component file contains "Tagged for"', () => {
    const files = ['app', 'components'].flatMap((d) => sourceFiles(path.join(src, d)));
    expect(files.length).toBeGreaterThan(0);
    const hits = files.filter((f) => readFileSync(f, 'utf8').includes('Tagged for'));
    expect(hits).toEqual([]);
  });

  it('the coverage-line helper is deleted', () => {
    expect(existsSync(path.join(src, 'lib', 'coverage-line.ts'))).toBe(false);
  });
});
