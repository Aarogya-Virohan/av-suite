/** Request access: a WhatsApp chat with AV support (decision M-1: access is granted from the console only). */
const SUPPORT = process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP || '';

/** Digits only, as wa.me expects (country code, no "+", no spaces). */
export function supportDigits(raw: string = SUPPORT): string {
  return raw.replace(/\D/g, '');
}

export function requestAccessText(what: string, clinicName?: string | null): string {
  const clinic = clinicName ? ` for ${clinicName}` : '';
  return `Hello AV support, we would like to use ${what}${clinic} in AV Suite. Please share the next steps.`;
}

/** wa.me link with the message filled in, or null when no support number is set. */
export function requestAccessLink(what: string, clinicName?: string | null, raw: string = SUPPORT): string | null {
  const digits = supportDigits(raw);
  if (digits.length < 8) return null;
  return `https://wa.me/${digits}?text=${encodeURIComponent(requestAccessText(what, clinicName))}`;
}

export const NO_SUPPORT_NUMBER_TEXT = 'Ask AV support to enable this tool.';
