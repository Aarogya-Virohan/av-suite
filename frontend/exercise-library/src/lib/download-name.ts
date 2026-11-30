/**
 * N2: one file name rule for every PDF the suite downloads:
 * "<Patient Name> (<document number>).pdf", for example
 * "Priya Sharma (INV-2627-000012).pdf". The server sends the same name in
 * Content-Disposition; this file reads that header and builds the same name
 * when the header is missing.
 */

// Characters Windows, macOS or Linux refuse in a file name, and control characters.
const ILLEGAL = /[\\/:*?"<>|\u0000-\u001f\u007f]/g;

function cleanPart(value: string | null | undefined, limit: number): string {
  return String(value ?? '')
    .normalize('NFC')
    .replace(ILLEGAL, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[ .]+|[ .]+$/g, '')
    .slice(0, limit)
    .replace(/^[ .]+|[ .]+$/g, '');
}

/** "Priya Sharma (INV-2627-000012)", no extension (also used as the print title). */
export function documentFileStem(patientName: string | null | undefined, documentNumber: string | null | undefined): string {
  const name = cleanPart(patientName, 80) || 'Patient';
  const number = cleanPart(documentNumber, 40) || 'document';
  return `${name} (${number})`;
}

/** "Priya Sharma (INV-2627-000012).pdf" */
export function documentFileName(patientName: string | null | undefined, documentNumber: string | null | undefined): string {
  return `${documentFileStem(patientName, documentNumber)}.pdf`;
}

/** File name from a Content-Disposition value: RFC 5987 filename* first, then filename. */
export function filenameFromDisposition(header: string | null | undefined): string | null {
  if (!header) return null;
  const star = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header);
  if (star) {
    try {
      const decoded = decodeURIComponent(star[1].trim());
      if (decoded) return decoded;
    } catch {
      /* malformed escape: use the plain filename below */
    }
  }
  const quoted = /filename\s*=\s*"((?:[^"\\]|\\.)*)"/i.exec(header);
  if (quoted && quoted[1]) return quoted[1].replace(/\\(.)/g, '$1');
  const bare = /filename\s*=\s*([^;]+)/i.exec(header);
  return bare && bare[1].trim() ? bare[1].trim() : null;
}
