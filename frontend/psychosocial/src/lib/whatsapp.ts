import { t, tp, type Lang } from '@/lib/i18n';

/**
 * WhatsApp click-to-chat link (manual send, per the agreed flow). Phone
 * handling matches the CRM's openWhatsApp: digits only, India code added
 * when missing.
 */
export function whatsappLink(phone: string | null | undefined, text: string): string | null {
  if (!phone) return null;
  const digits = phone.replace(/\D/g, '');
  // The API stores E.164 (+ and the country code): those digits are used as they are.
  if (phone.trim().startsWith('+') && digits.length >= 8) {
    return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
  }
  if (digits.length < 10) return null;
  const withCode = digits.startsWith('91') && digits.length > 10 ? digits : `91${digits.slice(-10)}`;
  return `https://wa.me/${withCode}?text=${encodeURIComponent(text)}`;
}

/**
 * The four texts the clinic sends. `lang` is the patient's saved language
 * (empty or unknown = English). Text typed by staff is never passed through here.
 */
export function screenerMessage(opts: {
  firstName: string;
  clinicName: string;
  url: string;
  minutes: number;
  expires: string;
  lang?: Lang;
}): string {
  const lang = opts.lang ?? 'en';
  return [
    t(lang, 'wa.hi', { firstName: opts.firstName }),
    tp(lang, 'wa.screener.intro', opts.minutes, { clinic: opts.clinicName, minutes: opts.minutes }),
    t(lang, 'wa.link', { url: opts.url }),
    t(lang, 'wa.screener.expiry', { expires: opts.expires }),
  ].join('\n\n');
}

export function reconsentMessage(opts: {
  firstName: string;
  clinicName: string;
  url: string;
  expires: string;
  lang?: Lang;
}): string {
  const lang = opts.lang ?? 'en';
  return [
    t(lang, 'wa.hi', { firstName: opts.firstName }),
    t(lang, 'wa.reconsent.intro', { clinic: opts.clinicName }),
    t(lang, 'wa.link', { url: opts.url }),
    t(lang, 'wa.expiry', { expires: opts.expires }),
  ].join('\n\n');
}

// Founders' wording (7 Nov): no scores or condition in the chat bubble.
export function reportMessage(opts: {
  firstName: string;
  clinicName: string;
  url: string;
  expires: string;
  birthYear: boolean;
  lang?: Lang;
}): string {
  const lang = opts.lang ?? 'en';
  return [
    t(lang, 'wa.hi', { firstName: opts.firstName }),
    t(lang, 'wa.report.intro', { clinic: opts.clinicName, url: opts.url }),
    opts.birthYear ? t(lang, 'wa.report.birthYear') : null,
    t(lang, 'wa.expiry', { expires: opts.expires }),
  ]
    .filter(Boolean)
    .join('\n\n');
}

/** Sent after a "new link" request is approved: the patient's own link works again. */
export function linkReopenedMessage(opts: { firstName: string; clinicName: string; expires: string; lang?: Lang }): string {
  const lang = opts.lang ?? 'en';
  return [
    t(lang, 'wa.hi', { firstName: opts.firstName }),
    t(lang, 'wa.reopened.intro', { clinic: opts.clinicName }),
    t(lang, 'wa.reopened.body', { expires: opts.expires }),
  ].join('\n\n');
}
