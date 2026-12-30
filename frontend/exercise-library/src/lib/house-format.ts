/** The house format of names and phone numbers (LIVE-E6), as the CRM shows them. */

/** Copy of initialsOf in the CRM's components/ui/brand.tsx. Change the original first. */
export function initialsOf(name: string | null | undefined): string {
  if (!name) return "?";
  const parts = name.replace(/^(dr|mr|mrs|ms)\.?\s+/i, "").trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
}

/**
 * +91 98765 43210, like displayPhone in the CRM's lib/phone.ts. This app has no
 * phone number package, so only Indian mobile numbers are grouped; any other
 * number is shown as stored.
 */
export function displayPhone(phone: string | null | undefined): string {
  if (!phone) return "";
  const mobile = /^(?:\+?91|0)?([6-9]\d{4})(\d{5})$/.exec(phone.replace(/[\s().-]/g, ""));
  return mobile ? `+91 ${mobile[1]} ${mobile[2]}` : phone;
}
