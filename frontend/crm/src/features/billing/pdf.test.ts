import { describe, expect, it } from 'vitest';
import { invoicePdfFilename } from './api';

describe('invoicePdfFilename (N2)', () => {
  it('matches the server file name', () => {
    expect(invoicePdfFilename('Priya Sharma', 'INV-2627-000042')).toBe('Priya Sharma (INV-2627-000042).pdf');
    expect(invoicePdfFilename('Priya Sharma', 'RCP-2627-000007')).toBe('Priya Sharma (RCP-2627-000007).pdf');
  });
  it('removes characters that are illegal in a file name', () => {
    expect(invoicePdfFilename('A/B: C', 'INV/2026 01')).toBe('A B C (INV 2026 01).pdf');
    expect(invoicePdfFilename('', '///')).toBe('Patient (document).pdf');
  });
});
