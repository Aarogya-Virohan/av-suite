'use client';

import { Lock } from 'lucide-react';
import { asset } from '@/lib/hub';
import { ApiError } from '@/lib/api';
import { supportedLang, t, type Lang, type MessageKey } from '@/lib/i18n';
import { LanguageMenu } from '@/lib/i18n/LanguageMenu';

/**
 * Clinic name the backend adds to a link error once the token matched
 * (T3-a #4: already completed, expired, cancelled). Never set on
 * LINK_NOT_FOUND or SCREENING_UNAVAILABLE; the header falls back to
 * "Your clinic".
 */
export function errorClinic(err: unknown): string | undefined {
  if (!(err instanceof ApiError)) return undefined;
  const name = err.details?.clinic_name;
  return typeof name === 'string' && name.trim() ? name : undefined;
}

/**
 * Pieces shared by the patient's public pages: the screener and the
 * consent-only link (S-D-037).
 */

const LINK_ERRORS = [
  'LINK_NOT_FOUND',
  'LINK_EXPIRED',
  'LINK_CANCELLED',
  'ALREADY_COMPLETED',
  'ALREADY_ANSWERED',
  'SCREENING_UNAVAILABLE',
  'RATE_LIMITED',
  'NETWORK',
] as const;
const REPORT_ERRORS = ['LINK_LOCKED', 'LINK_CANCELLED', 'LINK_EXPIRED'] as const;

/**
 * Title and body for an error code, in the patient's language. For anything
 * unexpected a patient never sees a technical message.
 */
export function errorCopy(
  lang: Lang,
  code: string | null,
  opts: { report?: boolean; consent?: boolean } = {},
): { title: string; body: string } {
  const pair = (prefix: string) => ({
    title: t(lang, `${prefix}.title` as MessageKey),
    // "Your answers have been received" has a title only; there is no body text to translate.
    body: prefix === 'err.ALREADY_COMPLETED' ? '' : t(lang, `${prefix}.body` as MessageKey),
  });
  if (opts.consent && code === 'CONSENT_TEXT_CHANGED') return pair('err.CONSENT_TEXT_CHANGED');
  if (opts.report && (REPORT_ERRORS as readonly (string | null)[]).includes(code)) return pair(`report.err.${code}`);
  if ((LINK_ERRORS as readonly (string | null)[]).includes(code)) return pair(`err.${code}`);
  return pair('err.fallback');
}

/**
 * Shown in the patient's language above a block (the consent text, a
 * questionnaire) that has no text in that language yet and is shown whole in
 * English. One line, so a block is never half in one language.
 */
export function BlockNotice({ lang, blockLang }: { lang: Lang; blockLang: string }) {
  if (supportedLang(blockLang) === lang) return null;
  return (
    <p lang={lang} className="mb-3 rounded-xl bg-grove-wash px-4 py-3 text-sm font-semibold leading-relaxed text-ink">
      {t(lang, 'block.english')}
    </p>
  );
}

export function Shell({
  clinic,
  children,
  footer,
  language,
}: {
  clinic?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  /** The patient's language and the way to change it. Every public page passes it. */
  language?: { lang: Lang; onChange: (next: Lang) => void };
}) {
  const lang = language?.lang ?? 'en';
  return (
    <div className="flex min-h-dvh flex-col bg-canvas">
      <header className="border-b border-line bg-card/80">
        <div className="mx-auto flex max-w-xl items-center gap-2 px-4 py-3 sm:gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center overflow-hidden rounded-[10px] bg-white p-1 shadow-card">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
          </span>
          <p className="min-w-0 text-sm font-semibold leading-tight text-ink [overflow-wrap:anywhere]">{clinic || t(lang, 'shell.yourClinic')}</p>
          <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-xs text-muted">
            <Lock className="h-3.5 w-3.5" aria-hidden="true" /> {t(lang, 'shell.private')}
          </span>
          {language ? <LanguageMenu lang={language.lang} onChange={language.onChange} label={t(language.lang, 'lang.label')} /> : null}
        </div>
      </header>
      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col px-4 py-6 sm:py-10">{children}</main>
      {footer ? <footer className="mx-auto w-full max-w-xl px-4 pb-6">{footer}</footer> : null}
    </div>
  );
}
