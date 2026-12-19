import { HeartHandshake, Phone } from 'lucide-react';
import { around, t, type Lang } from '@/lib/i18n';
import { directionOf } from '@/lib/i18n/runtime';

/**
 * The clinic phone as a tel: number: digits and a leading + only (6 to 15
 * digits), or null. The server sends the phone spaced for reading
 * (+91 98100 12345) and applies the same rule; this keeps the link clean and
 * safe whatever arrives.
 */
export function telNumber(phone: string | null | undefined): string | null {
  const text = (phone ?? '').trim();
  const digits = text.replace(/\D/g, '');
  if (digits.length < 6 || digits.length > 15) return null;
  return `${text.startsWith('+') ? '+' : ''}${digits}`;
}

/**
 * Support card (S-D-043). The same calm message for every patient: after the
 * form, from the screen after a question 9 answer of 1 or more, and on the
 * report page. Clinic first, helpline second, emergency last. It never says
 * why it is shown.
 */
export function SupportCard({
  lang,
  clinic,
  phone,
  activities = false,
}: {
  lang: Lang;
  clinic: string;
  phone: string | null | undefined;
  activities?: boolean;
}) {
  const tel = telNumber(phone);
  // Right to left (Urdu, Arabic): isolate the clinic name (FSI..PDI) and the
  // number (LRI..PDI) so the parts of a spaced number keep their order. Left to
  // right languages get no extra characters.
  const rtl = directionOf(lang) === 'rtl';
  const clinicText = rtl ? `\u2068${clinic}\u2069` : clinic;
  const shown = tel ? (phone ?? '').trim() : '';
  const phoneText = rtl ? `\u2066${shown}\u2069` : shown;
  const [beforePhone, afterPhone] = tel
    ? around(t(lang, 'support.message', { clinic: clinicText }), 'phone')
    : [t(lang, 'support.messageNoPhone', { clinic: clinicText }), ''];
  const button =
    'flex min-h-12 items-center justify-center gap-2 rounded-xl px-3 py-2 text-center font-semibold';
  return (
    <section
      aria-labelledby="support-msg"
      data-testid="support-card"
      className="rounded-2xl border border-logo-teal/40 bg-logo-teal-wash p-5 text-ink"
    >
      <div className="flex gap-3">
        <HeartHandshake className="mt-0.5 h-5 w-5 shrink-0 text-logo-teal-ink" aria-hidden="true" />
        <p id="support-msg" className="text-[15px] leading-relaxed text-ink-2">
          {beforePhone}
          {tel ? (
            // dir="ltr" also isolates the number in the browser's own bidi handling.
            <span data-testid="support-phone" dir="ltr" className="whitespace-nowrap">
              {phoneText}
            </span>
          ) : null}
          {afterPhone}
        </p>
      </div>
      <div className="mt-4 grid gap-2 sm:grid-cols-3">
        {tel ? (
          <a href={`tel:${tel}`} className={`${button} bg-logo-teal-ink text-white`}>
            <Phone className="h-4 w-4 shrink-0" aria-hidden="true" /> {t(lang, 'support.callClinic')}
          </a>
        ) : null}
        <a
          href="tel:14416"
          className={`${button} ${tel ? 'border border-logo-teal-ink bg-card text-logo-teal-ink' : 'bg-logo-teal-ink text-white'}`}
        >
          <Phone className="h-4 w-4 shrink-0" aria-hidden="true" /> {t(lang, 'support.call')}
        </a>
        <a href="tel:112" className={`${button} border border-logo-teal-ink bg-card text-logo-teal-ink`}>
          <Phone className="h-4 w-4 shrink-0" aria-hidden="true" /> {t(lang, 'support.call112')}
        </a>
      </div>
      {activities ? <p className="mt-4 text-sm leading-relaxed text-ink-2">{t(lang, 'report.activities')}</p> : null}
    </section>
  );
}
