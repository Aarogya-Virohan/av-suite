'use client';

import { useParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, Clock, CloudOff, Loader2 } from 'lucide-react';
import { ApiError, publicApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { dateText, supportedLang, t, type Lang } from '@/lib/i18n';
import { usePatientLanguage } from '@/lib/i18n/use-language';
import type { ReconsentState } from '@/lib/types';
import { Button } from '@/components/ui/brand';
import { BlockNotice, Shell, errorClinic, errorCopy } from '@/components/screening/public';

type Phase =
  | { kind: 'loading' }
  | { kind: 'error'; code: string | null; message: string; clinic?: string }
  | { kind: 'ask' }
  | { kind: 'granted' }
  | { kind: 'declined' };

/**
 * Consent-only link sent after a patient withdrew (founders' Q7 = 7B). The
 * patient reads the current consent text and says yes or no on their own
 * phone. Nothing about them or their results is shown here.
 */
export default function ReconsentPage() {
  const { token } = useParams<{ token: string }>();
  const { lang, explicit, ready, choose, adopt } = usePatientLanguage();
  // The language the texts held in `state` were asked for.
  const [textsFor, setTextsFor] = useState<Lang | null>(null);
  const [state, setState] = useState<ReconsentState | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: 'loading' });
  // The tick belongs to the consent text version it was given for: a different text clears it.
  const [agreedFor, setAgreedFor] = useState<string | null>(null);
  const agree = agreedFor !== null && agreedFor === state?.consent.text_version;
  const [busy, setBusy] = useState<'yes' | 'no' | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);

  const show = (s: ReconsentState) => {
    setState(s);
    setPhase(s.state === 'granted' ? { kind: 'granted' } : s.state === 'declined' ? { kind: 'declined' } : { kind: 'ask' });
  };
  const fail = (err: unknown) =>
    setPhase(
      err instanceof ApiError
        ? { kind: 'error', code: err.code, message: err.message, clinic: errorClinic(err) }
        : { kind: 'error', code: null, message: 'Something went wrong.' },
    );

  // No language in the request: the server uses the patient's saved language, then English.
  const fetchState = (asked: Lang | null) =>
    publicApi.get<ReconsentState>(`/screener/reconsent/${token}${asked ? `?lang=${asked}` : ''}`).then((s) => {
      adopt(s.preferred_language);
      setTextsFor(asked ?? supportedLang(s.preferred_language) ?? 'en');
      return s;
    });

  useEffect(() => {
    if (!ready) return;
    let alive = true;
    fetchState(explicit).then(
      (s) => alive && show(s),
      (e) => alive && fail(e),
    );
    return () => {
      alive = false;
    };
    // The first load uses the pick kept in this browser; a later pick is handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, ready]);

  // The patient changed language: fetch the consent text again, keep the answer box as it is.
  useEffect(() => {
    if (!state || state.state !== 'pending' || textsFor === null || textsFor === lang) return;
    let alive = true;
    fetchState(lang).then(
      (fresh) => alive && setState((prev) => (prev ? { ...prev, consent: fresh.consent } : prev)),
      () => alive && setTextsFor(lang),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang, state, textsFor]);

  useEffect(() => {
    headingRef.current?.focus();
  }, [phase.kind]);

  const answer = async (accept: boolean) => {
    if (!state) return;
    setBusy(accept ? 'yes' : 'no');
    try {
      show(
        await publicApi.post<ReconsentState>(`/screener/reconsent/${token}/answer?lang=${lang}`, {
          accept,
          text_version: accept ? state.consent.text_version : null,
        }),
      );
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  };

  const language = { lang, onChange: choose };
  const consentLang: Lang = supportedLang(state?.consent.language) ?? 'en';

  if (phase.kind === 'loading') {
    return (
      <Shell language={language}>
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="h-7 w-7 animate-spin text-grove" aria-label={t(lang, 'loading.page')} />
        </div>
      </Shell>
    );
  }

  if (phase.kind === 'error') {
    const copy = errorCopy(lang, phase.code, { consent: true });
    const done = phase.code === 'ALREADY_ANSWERED';
    return (
      <Shell clinic={state?.clinic_name || phase.clinic} language={language}>
        <div className="animate-rise rounded-2xl border border-line bg-card p-6 text-center shadow-card sm:p-8">
          <span className={cn('mx-auto grid h-12 w-12 place-items-center rounded-full', done ? 'bg-grove-wash text-grove' : 'bg-warn-wash text-warn')}>
            {done ? <CheckCircle2 className="h-6 w-6" /> : phase.code === 'NETWORK' ? <CloudOff className="h-6 w-6" /> : <Clock className="h-6 w-6" />}
          </span>
          <h1 ref={headingRef} tabIndex={-1} className="mt-4 font-display text-xl font-bold text-ink outline-none">
            {copy.title}
          </h1>
          <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{copy.body}</p>
          {phase.code === 'NETWORK' || phase.code === 'RATE_LIMITED' || phase.code === null || phase.code === 'CONSENT_TEXT_CHANGED' ? (
            <Button className="mt-6 h-12 px-6" onClick={() => window.location.reload()}>
              {t(lang, 'action.tryAgain')}
            </Button>
          ) : null}
        </div>
      </Shell>
    );
  }

  if (!state) return null;

  if (phase.kind === 'granted' || phase.kind === 'declined') {
    const yes = phase.kind === 'granted';
    return (
      <Shell clinic={state.clinic_name} language={language}>
        <div className="animate-rise rounded-2xl border border-line bg-card p-6 text-center shadow-card sm:p-8">
          <span className={cn('mx-auto grid h-12 w-12 place-items-center rounded-full', yes ? 'bg-grove-wash text-grove' : 'bg-slate-100 text-ink-2')}>
            <Check className="h-6 w-6" />
          </span>
          <h1 ref={headingRef} tabIndex={-1} className="mt-4 font-display text-xl font-bold text-ink outline-none">
            {yes ? t(lang, 'reconsent.grantedTitle') : t(lang, 'reconsent.declinedTitle')}
          </h1>
          <p className="mt-2 text-[15px] leading-relaxed text-ink-2">
            {yes ? t(lang, 'reconsent.grantedBody') : t(lang, 'reconsent.declinedBody')}
          </p>
        </div>
      </Shell>
    );
  }

  return (
    <Shell
      clinic={state.clinic_name}
      language={language}
      footer={<p className="text-center text-xs text-muted">{t(lang, 'reconsent.footer', { date: dateText(lang, state.expires_at) })}</p>}
    >
      <BlockNotice lang={lang} blockLang={consentLang} />
      <div lang={consentLang} className="animate-rise rounded-2xl border border-line bg-card p-6 shadow-card sm:p-8">
        <h1 ref={headingRef} tabIndex={-1} className="font-display text-2xl font-bold tracking-tight text-ink outline-none">
          {t(consentLang, 'reconsent.title')}
        </h1>
        <p className="mt-2 text-[15px] text-ink-2">{t(consentLang, 'reconsent.intro')}</p>
        <div className="mt-5 space-y-3 rounded-xl bg-canvas/60 p-4 text-[15px] leading-relaxed text-ink-2">
          {state.consent.paragraphs.map((p) => (
            <p key={p}>{p}</p>
          ))}
        </div>
        <label className="mt-6 flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-canvas/60 p-4 focus-within:ring-2 focus-within:ring-grove/40">
          <input
            type="checkbox"
            checked={agree}
            onChange={(e) => setAgreedFor(e.target.checked ? (state?.consent.text_version ?? null) : null)}
            className="mt-0.5 h-6 w-6 shrink-0 cursor-pointer accent-[#1c7a54]"
          />
          <span className="text-[15px] font-semibold text-ink">{t(consentLang, 'reconsent.agree')}</span>
        </label>
        <div className="mt-6 flex flex-col gap-3">
          <Button className="h-12 text-base" disabled={!agree || busy !== null} onClick={() => answer(true)}>
            {busy === 'yes' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {t(consentLang, 'reconsent.yes')}
          </Button>
          <Button variant="ghost" className="h-12" disabled={busy !== null} onClick={() => answer(false)}>
            {busy === 'no' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {t(consentLang, 'reconsent.no')}
          </Button>
        </div>
      </div>
    </Shell>
  );
}
