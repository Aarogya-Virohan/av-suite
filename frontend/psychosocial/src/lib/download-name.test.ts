import { describe, expect, it } from 'vitest';
import { documentFileName, documentFileStem, filenameFromDisposition } from './download-name';

describe('documentFileName (N2)', () => {
  it('is "<Patient Name> (<number>).pdf"', () => {
    expect(documentFileName('Priya Sharma', 'INV-2627-000012')).toBe('Priya Sharma (INV-2627-000012).pdf');
    expect(documentFileName('Priya Sharma', 'RCP-2627-000031')).toBe('Priya Sharma (RCP-2627-000031).pdf');
    expect(documentFileName('Priya Sharma', 'ASC-RX-000007')).toBe('Priya Sharma (ASC-RX-000007).pdf');
  });
  it('strips characters that cannot be in a file name', () => {
    expect(documentFileName('A/B:C*?"<>|\\ D..', 'X')).toBe('A B C D (X).pdf');
  });
  it('keeps letters of other scripts', () => {
    expect(documentFileName('प्रिया शर्मा', 'ASC-POS-000004')).toBe('प्रिया शर्मा (ASC-POS-000004).pdf');
  });
  it('never gives an empty name', () => {
    expect(documentFileName('', '')).toBe('Patient (document).pdf');
    expect(documentFileName('  ...  ', 'n')).toBe('Patient (n).pdf');
  });
  it('stem has no extension', () => {
    expect(documentFileStem('Priya', 'INV-1')).toBe('Priya (INV-1)');
  });
});

describe('filenameFromDisposition', () => {
  it('reads the quoted filename', () => {
    expect(filenameFromDisposition('attachment; filename="Priya Sharma (INV-1).pdf"')).toBe('Priya Sharma (INV-1).pdf');
  });
  it('prefers the RFC 5987 form', () => {
    const h = `attachment; filename="Patient (ASC-RX-000007).pdf"; filename*=UTF-8''%E0%A4%AA%E0%A5%8D%E0%A4%B0%20%28ASC-RX-000007%29.pdf`;
    expect(filenameFromDisposition(h)).toBe('प्र (ASC-RX-000007).pdf');
  });
  it('returns null without a header', () => {
    expect(filenameFromDisposition(null)).toBeNull();
    expect(filenameFromDisposition('attachment')).toBeNull();
  });
});
