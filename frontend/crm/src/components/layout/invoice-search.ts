/**
 * The text to look for in the invoice list when a search looks like an invoice number
 * ("INV-2627-000004", "inv 2627 4", "2627-000004"), else null. Names, phone numbers and
 * patient IDs are never sent to the invoice list.
 */
export function invoiceSearchTerm(text: string): string | null {
  const t = text.trim().toUpperCase().replace(/[\s-]+/g, '-');
  // Without "INV" the first part must be a financial year (2627), so a phone number with a
  // space in it ("9812 345678") is not taken for an invoice.
  const bare = /^([2-5]\d)(\d{2})-\d{1,6}$/.exec(t);
  if (bare) return Number(bare[2]) === Number(bare[1]) + 1 ? t : null;
  const compact = /^INV(\d{4})(\d{6})$/.exec(t);
  if (compact) return `INV-${compact[1]}-${compact[2]}`;
  const m = /^INV-?(\d[\d-]{0,20})$/.exec(t);
  return m ? `INV-${m[1]}` : null;
}
