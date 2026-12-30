'use client';

import { useParams } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, CheckCircle2, Clock, CloudOff, Loader2, ShieldCheck } from 'lucide-react';
import { ApiError, publicApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { PATIENT_TITLES } from '@/lib/severity';
import { around, dateText, supportedLang, t, tp, type Lang, type MessageKey } from '@/lib/i18n';
import { usePatientLanguage } from '@/lib/i18n/use-language';
import type { AnswerResult, InstrumentId, Item, ScreenerQuestionnaire, ScreenerState, SubmitResult } from '@/lib/types';
import { Button } from '@/components/ui/brand';
import { BlockNotice, Shell, errorClinic, errorCopy } from '@/components/screening/public';
import { LinkStopped } from '@/components/screening/LinkStopped';
import { SupportCard } from '@/components/screening/SupportCard';

type Phase =
  | { kind: 'loading' }
  | { kind: 'error'; code: string | null; clinic?: string; requested?: boolean }
  | { kind: 'consent' }
  | { kind: 'intro' }
  | { kind: 'question' }
  | { kind: 'submit' }
  | { kind: 'between'; next: InstrumentId }
  | { kind: 'done' }
  | { kind: 'withdrawn'; declined: boolean };

type SaveState = 'idle' | 'saving' | 'retrying' | 'failed';

interface PendingSave {
  instrumentId: InstrumentId;
  itemId: string;
  value: number;
}


function firstOpenItem(q: ScreenerQuestionnaire): number {
  const idx = q.instrument.items.findIndex((it) => !(it.id in q.answers));
  return idx === -1 ? q.instrument.items.length : idx;
}

function scoredDone(q: ScreenerQuestionnaire): boolean {
  return q.instrument.items.every((it) => !it.scored || it.id in q.answers);
}

export default function ScreenerPage() {
  const { token } = useParams<{ token: string }>();
  const { lang, explicit, ready, choose, adopt } = usePatientLanguage();
  // The language the texts held in `state` were asked for.
  const [textsFor, setTextsFor] = useState<Lang | null>(null);
  const [state, setState] = useState<ScreenerState | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: 'loading' });
  const [qi, setQi] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  // The tick belongs to the consent text version it was given for: a different text clears it.
  const [agreedFor, setAgreedFor] = useState<string | null>(null);
  const agree = agreedFor !== null && agreedFor === state?.consent.text_version;
  const [busy, setBusy] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>('idle');
  const [confirmWithdraw, setConfirmWithdraw] = useState(false);
  const [flags, setFlags] = useState({ support: false });
  const queue = useRef<PendingSave[]>([]);
  const draining = useRef<Promise<void> | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);

  const fail = useCallback((err: unknown) => {
    if (err instanceof ApiError) {
      setPhase({ kind: 'error', code: err.code, clinic: errorClinic(err), requested: err.details?.new_link_requested === true });
    } else {
      setPhase({ kind: 'error', code: null });
    }
  }, []);

  const apply = useCallback((s: ScreenerState) => {
    setState(s);
    // The server decides from the saved answers, so the card survives a reload.
    setFlags((f) => ({ support: f.support || s.show_support_contacts }));
    const idx = Math.max(0, s.questionnaires.findIndex((q) => q.instrument.id === s.current_instrument_id));
    setQi(idx);
    setSelected(null);
    if (s.consent.required) {
      setPhase({ kind: 'consent' });
      return;
    }
    const q = s.questionnaires[idx];
    const started = Object.keys(q.answers).length > 0;
    if (!started) setPhase({ kind: 'intro' });
    else if (firstOpenItem(q) >= q.instrument.items.length) setPhase({ kind: 'submit' });
    else setPhase({ kind: 'question' });
  }, []);

  // Without a language in the request the server uses the patient's saved
  // language, then English; the page then moves to the browser's if there is none.
  const fetchState = useCallback(
    (asked: Lang | null) =>
      publicApi.get<ScreenerState>(`/screener/${token}${asked ? `?lang=${asked}` : ''}`).then((s) => {
        adopt(s.preferred_language);
        setTextsFor(asked ?? supportedLang(s.preferred_language) ?? 'en');
        return s;
      }),
    [token, adopt],
  );

  const load = useCallback(() => fetchState(explicit).then(apply, fail), [fetchState, explicit, apply, fail]);

  useEffect(() => {
    if (!ready) return;
    let alive = true;
    fetchState(explicit).then(
      (s) => alive && apply(s),
      (err) => alive && fail(err),
    );
    return () => {
      alive = false;
    };
    // The first load uses the pick kept in this browser; a later pick is handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, ready, fetchState, apply, fail]);

  // The patient changed language (or the saved or browser language was found
  // after the first load): fetch the texts again and keep the page where it is.
  const refreshing = useRef(false);
  const [refreshTick, setRefreshTick] = useState(0);
  useEffect(() => {
    if (!state || textsFor === null || textsFor === lang || refreshing.current) return;
    refreshing.current = true;
    fetchState(lang)
      .then((fresh) =>
        setState((prev) =>
          prev
            ? {
                ...prev,
                consent: { ...fresh.consent, required: prev.consent.required },
                questionnaires: prev.questionnaires.map((old) => {
                  const next = fresh.questionnaires.find((x) => x.instrument.id === old.instrument.id);
                  return next ? { ...old, instrument: next.instrument } : old;
                }),
              }
            : prev,
        ),
      )
      .catch(() => setTextsFor(lang)) // keep what is on screen rather than retry in a loop
      .finally(() => {
        refreshing.current = false;
        setRefreshTick((n) => n + 1);
      });
  }, [lang, state, textsFor, fetchState, refreshTick]);

  const reload = () => {
    setPhase({ kind: 'loading' });
    void load();
  };

  const q = state?.questionnaires[qi] ?? null;
  const itemIndex = q ? firstOpenItem(q) : 0;
  const item: Item | null = q && itemIndex < q.instrument.items.length ? q.instrument.items[itemIndex] : null;
  const options = item ? item.options ?? q!.instrument.options : [];
  const scoredCount = q ? q.instrument.items.filter((i) => i.scored).length : 0;
  const multi = (state?.questionnaires.length ?? 0) > 1;
  // Each block (the consent text, one questionnaire) is shown whole in one
  // language: the patient's, or English when it has no text in theirs yet.
  const consentLang: Lang = supportedLang(state?.consent.language) ?? 'en';
  const qLang: Lang = supportedLang(q?.instrument.language) ?? 'en';
  const language = { lang, onChange: choose };

  useEffect(() => {
    headingRef.current?.focus();
  }, [phase.kind, itemIndex, qi]);

  // On the optional question right after the scored ones, the support card sits
  // above the question so a phone shows it without scrolling. The flag arrives
  // after the answer is saved, so scroll to the top once when it first appears
  // there. Other questions keep their normal focus and scroll.
  const cardAbove = phase.kind === 'question' && flags.support && item !== null && !item.scored;
  const scrolledForCard = useRef(false);
  useEffect(() => {
    if (!cardAbove || scrolledForCard.current) return;
    scrolledForCard.current = true;
    window.scrollTo({ top: 0 });
  }, [cardAbove]);

  // Sequential, retried auto-save. The patient moves on at once; answers
  // are sent in order in the background (SRS 3.4 and 3.5).
  const drain = useCallback(async () => {
    if (draining.current) return draining.current;
    const run = async () => {
      while (queue.current.length) {
        const next = queue.current[0];
        let attempt = 0;
        for (;;) {
          setSaveState(attempt === 0 ? 'saving' : 'retrying');
          try {
            const saved = await publicApi.post<AnswerResult>(`/screener/${token}/answers`, {
              instrument_id: next.instrumentId,
              item_id: next.itemId,
              value: next.value,
            });
            queue.current.shift();
            // Once shown, the card stays until the form ends.
            if (saved?.show_support_contacts) setFlags({ support: true });
            break;
          } catch (err) {
            const e = err as ApiError;
            const transient = e.status === 0 || e.status >= 500 || e.status === 429;
            if (transient && attempt < 6) {
              attempt += 1;
              await new Promise((r) => setTimeout(r, Math.min(8000, 600 * 2 ** attempt)));
              continue;
            }
            queue.current = [];
            setSaveState('failed');
            if (e.code === 'ANSWER_LOCKED' || e.code === 'OUT_OF_ORDER') {
              await load(); // the server is the source of truth
              return;
            }
            fail(err);
            return;
          }
        }
      }
      setSaveState('idle');
    };
    draining.current = run().finally(() => {
      draining.current = null;
    });
    return draining.current;
  }, [token, load, fail]);

  function answer(value: number | null) {
    if (!state || !q || !item) return;
    if (value !== null) {
      const updated = { ...q, answers: { ...q.answers, [item.id]: value } };
      const qs = state.questionnaires.map((x, i) => (i === qi ? updated : x));
      setState({ ...state, questionnaires: qs });
      queue.current.push({ instrumentId: q.instrument.id, itemId: item.id, value });
      void drain();
      const nextOpen = firstOpenItem(updated);
      setSelected(null);
      if (nextOpen >= updated.instrument.items.length) setPhase({ kind: 'submit' });
    } else {
      // Skipping the optional, unscored difficulty question.
      setSelected(null);
      setPhase({ kind: 'submit' });
    }
  }

  async function giveConsent() {
    if (!state) return;
    setBusy(true);
    try {
      await publicApi.post(`/screener/${token}/consent`, { text_version: state.consent.text_version });
      setState({ ...state, consent: { ...state.consent, required: false } });
      setPhase({ kind: 'intro' });
    } catch (err) {
      if (err instanceof ApiError && err.code === 'CONSENT_TEXT_CHANGED') await load();
      else fail(err);
    } finally {
      setBusy(false);
    }
  }

  async function withdraw() {
    setBusy(true);
    try {
      await publicApi.post(`/screener/${token}/withdraw`);
      queue.current = [];
      // Said no on the first page: nothing was agreed yet, so nothing was "withdrawn".
      setPhase({ kind: 'withdrawn', declined: phase.kind === 'consent' });
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
      setConfirmWithdraw(false);
    }
  }

  async function submit() {
    if (!state || !q) return;
    setBusy(true);
    try {
      await drain();
      if (queue.current.length) return;
      const res = await publicApi.post<SubmitResult>(`/screener/${token}/submit`, { instrument_id: q.instrument.id });
      if (res.show_support_contacts) setFlags({ support: true });
      const qs = state.questionnaires.map((x, i) => (i === qi ? { ...x, status: 'completed' as const } : x));
      setState({ ...state, questionnaires: qs });
      if (res.assignment_complete || !res.next_instrument_id) {
        setPhase({ kind: 'done' });
      } else {
        setPhase({ kind: 'between', next: res.next_instrument_id });
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 0) setSaveState('failed');
      else if (err instanceof ApiError && (err.code === 'INCOMPLETE' || err.code === 'OUT_OF_ORDER')) await load();
      else fail(err);
    } finally {
      setBusy(false);
    }
  }

  const onOptionKey = (e: React.KeyboardEvent, idx: number) => {
    if (!['ArrowDown', 'ArrowRight', 'ArrowUp', 'ArrowLeft'].includes(e.key)) return;
    e.preventDefault();
    const dir = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : -1;
    const next = (idx + dir + options.length) % options.length;
    setSelected(options[next].value);
    const el = document.getElementById(`opt-${next}`);
    el?.focus();
  };

  const footer = useMemo(() => {
    if (!state || ['error', 'withdrawn', 'done', 'loading'].includes(phase.kind)) return null;
    return (
      <div className="space-y-3 border-t border-line pt-4 text-center text-xs text-muted">
        <p className="inline-flex items-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          {t(lang, 'footer.privacy', { date: dateText(lang, state.expires_at, true) })}
        </p>
        {phase.kind !== 'consent' ? (
          <p>
            <button type="button" className="cursor-pointer underline hover:text-ink" onClick={() => setConfirmWithdraw(true)}>
              {t(lang, 'footer.withdraw')}
            </button>
          </p>
        ) : null}
      </div>
    );
  }, [state, phase.kind, lang]);

  // ---------------------------------------------------------------- render
  if (phase.kind === 'loading') {
    return (
      <Shell language={language}>
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="h-7 w-7 animate-spin text-grove" aria-label={t(lang, 'loading.questions')} />
        </div>
      </Shell>
    );
  }

  if (phase.kind === 'error' && phase.code === 'LINK_EXPIRED') {
    return (
      <Shell clinic={state?.clinic_name || phase.clinic} language={language}>
        <LinkStopped lang={lang} token={token} requested={phase.requested === true} headingRef={headingRef} onReload={reload} onError={fail} />
      </Shell>
    );
  }

  if (phase.kind === 'error') {
    const copy = errorCopy(lang, phase.code);
    const done = phase.code === 'ALREADY_COMPLETED';
    return (
      <Shell clinic={state?.clinic_name || phase.clinic} language={language}>
        <div className="animate-rise rounded-2xl border border-line bg-card p-6 text-center shadow-card sm:p-8">
          <span className={cn('mx-auto grid h-12 w-12 place-items-center rounded-full', done ? 'bg-grove-wash text-grove' : 'bg-warn-wash text-warn')}>
            {done ? <CheckCircle2 className="h-6 w-6" /> : phase.code === 'NETWORK' ? <CloudOff className="h-6 w-6" /> : <Clock className="h-6 w-6" />}
          </span>
          <h1 ref={headingRef} tabIndex={-1} className="mt-4 font-display text-xl font-bold text-ink outline-none">
            {copy.title}
          </h1>
          {copy.body ? <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{copy.body}</p> : null}
          {phase.code === 'NETWORK' || phase.code === 'RATE_LIMITED' || phase.code === null ? (
            <Button className="mt-6 h-12 px-6" onClick={reload}>
              {t(lang, 'action.tryAgain')}
            </Button>
          ) : null}
        </div>
      </Shell>
    );
  }

  if (!state || !q) return null;

  const declining = phase.kind === 'consent';
  const withdrawDialog = confirmWithdraw ? (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-midnight/55 p-4 sm:items-center" role="presentation">
      <div role="alertdialog" aria-modal="true" aria-labelledby="wd-title" aria-describedby="wd-body" className="w-full max-w-md rounded-2xl bg-card p-6 shadow-2xl">
        <h2 id="wd-title" className="font-display text-lg font-bold text-ink">
          {t(lang, declining ? 'consent.decline' : 'withdraw.title')}
        </h2>
        <p id="wd-body" className="mt-2 text-[15px] text-ink-2">
          {t(lang, 'withdraw.body')}
        </p>
        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" className="h-12" onClick={() => setConfirmWithdraw(false)} autoFocus>
            {t(lang, 'withdraw.keep')}
          </Button>
          <Button className="h-12 border-danger bg-none bg-danger hover:bg-danger" onClick={withdraw} disabled={busy}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {t(lang, declining ? 'consent.decline' : 'withdraw.confirm')}
          </Button>
        </div>
      </div>
    </div>
  ) : null;

  if (phase.kind === 'withdrawn') {
    return (
      <Shell clinic={state.clinic_name} language={language}>
        <div className="animate-rise rounded-2xl border border-line bg-card p-6 text-center shadow-card sm:p-8">
          <span className="mx-auto grid h-12 w-12 place-items-center rounded-full bg-slate-100 text-ink-2">
            <Check className="h-6 w-6" />
          </span>
          <h1 ref={headingRef} tabIndex={-1} className="mt-4 font-display text-xl font-bold text-ink outline-none">
            {t(lang, phase.declined ? 'reconsent.declinedTitle' : 'withdrawn.title')}
          </h1>
          <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{t(lang, phase.declined ? 'reconsent.declinedBody' : 'withdrawn.body')}</p>
        </div>
      </Shell>
    );
  }

  if (phase.kind === 'consent') {
    return (
      <Shell clinic={state.clinic_name} footer={footer} language={language}>
        <BlockNotice lang={lang} blockLang={consentLang} />
        <div lang={consentLang} className="animate-rise rounded-2xl border border-line bg-card p-6 shadow-card sm:p-8">
          <h1 ref={headingRef} tabIndex={-1} className="font-display text-2xl font-bold tracking-tight text-ink outline-none">
            {state.consent.title}
          </h1>
          <div className="mt-4 space-y-3 text-[15px] leading-relaxed text-ink-2">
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
            <span className="text-[15px] font-semibold text-ink">{t(consentLang, 'consent.agree')}</span>
          </label>
          <div className="mt-6 flex flex-col gap-3">
            <Button className="h-12 text-base" disabled={!agree || busy} onClick={giveConsent}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              {t(consentLang, 'consent.continue')}
            </Button>
            <Button variant="ghost" className="h-12" onClick={() => setConfirmWithdraw(true)}>
              {t(consentLang, 'consent.decline')}
            </Button>
          </div>
        </div>
        {withdrawDialog}
      </Shell>
    );
  }

  const titleOf = (id: InstrumentId, l: Lang) => ({
    title: t(l, `${id}.title` as MessageKey),
    blurb: t(l, `${id}.blurb` as MessageKey),
    minutes: PATIENT_TITLES[id].minutes,
  });
  const title = titleOf(q.instrument.id, qLang);
  const support = <SupportCard lang={lang} clinic={state.clinic_name} phone={state.clinic_phone} />;
  const partLabel = multi ? t(qLang, 'intro.part', { n: qi + 1, total: state.questionnaires.length }) : null;

  if (phase.kind === 'intro') {
    return (
      <Shell clinic={state.clinic_name} footer={footer} language={language}>
        <BlockNotice lang={lang} blockLang={qLang} />
        <div lang={qLang} className="animate-rise rounded-2xl border border-line bg-card p-6 shadow-card sm:p-8">
          {partLabel ? <p className="text-xs font-semibold uppercase tracking-wide text-grove">{partLabel}</p> : null}
          <h1 ref={headingRef} tabIndex={-1} className="mt-1 font-display text-2xl font-bold tracking-tight text-ink outline-none">
            {title.title}
          </h1>
          <p className="mt-2 text-[15px] text-ink-2">{title.blurb}</p>
          <ul className="mt-5 space-y-2 text-[15px] text-ink-2">
            <li className="flex gap-2">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-grove" aria-hidden="true" />
              {tp(qLang, 'intro.questions', scoredCount, { minutes: title.minutes })}
            </li>
            <li className="flex gap-2">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-grove" aria-hidden="true" />
              {t(qLang, 'intro.noWrong')}
            </li>
            <li className="flex gap-2">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-grove" aria-hidden="true" />
              {t(qLang, 'intro.saved')}
            </li>
            <li className="flex gap-2">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-grove" aria-hidden="true" />
              {t(qLang, 'intro.noBack')}
            </li>
          </ul>
          <Button className="mt-7 h-12 w-full text-base" onClick={() => setPhase({ kind: 'question' })}>
            {t(qLang, 'intro.start')}
          </Button>
        </div>
        {flags.support ? <div className="mt-4">{support}</div> : null}
        {withdrawDialog}
      </Shell>
    );
  }

  if (phase.kind === 'between') {
    const next = state.questionnaires.find((x) => x.instrument.id === phase.next)!;
    const nextLang: Lang = supportedLang(next.instrument.language) ?? 'en';
    const nt = titleOf(phase.next, nextLang);
    const [beforeTitle, afterTitle] = around(
      tp(nextLang, 'between.next', next.instrument.items.filter((i) => i.scored).length, { minutes: nt.minutes }),
      'title',
    );
    return (
      <Shell clinic={state.clinic_name} footer={footer} language={language}>
        <div className="space-y-4">
          <BlockNotice lang={lang} blockLang={nextLang} />
          <div lang={nextLang} className="animate-rise rounded-2xl border border-line bg-card p-6 shadow-card sm:p-8">
            <span className="grid h-11 w-11 place-items-center rounded-full bg-grove-wash text-grove">
              <Check className="h-5 w-5" />
            </span>
            <h1 ref={headingRef} tabIndex={-1} className="mt-4 font-display text-xl font-bold text-ink outline-none">
              {t(nextLang, 'between.title')}
            </h1>
            <p className="mt-2 text-[15px] text-ink-2">
              {beforeTitle}
              <span className="font-semibold text-ink">{nt.title}</span>
              {afterTitle}
            </p>
            <Button
              className="mt-6 h-12 w-full text-base"
              onClick={() => {
                const idx = state.questionnaires.findIndex((x) => x.instrument.id === phase.next);
                setQi(idx);
                setPhase({ kind: 'intro' });
              }}
            >
              {t(nextLang, 'between.continue')}
            </Button>
          </div>
          {flags.support ? support : null}
        </div>
        {withdrawDialog}
      </Shell>
    );
  }

  if (phase.kind === 'done') {
    return (
      <Shell clinic={state.clinic_name} language={language}>
        <div className="space-y-4">
          <div className="animate-rise rounded-2xl border border-line bg-card p-6 text-center shadow-card sm:p-8">
            <span className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-grove-wash text-grove">
              <CheckCircle2 className="h-7 w-7" />
            </span>
            <h1 ref={headingRef} tabIndex={-1} className="mt-4 font-display text-2xl font-bold text-ink outline-none">
              {t(lang, 'done.title')}
            </h1>
            {/* Founders' decision F2 and S-D-043: the same calm message and the same
                support card for every patient, whatever the score. No hint of a result. */}
            <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{t(lang, 'done.body')}</p>
          </div>
          {support}
        </div>
      </Shell>
    );
  }

  if (phase.kind === 'submit') {
    return (
      <Shell clinic={state.clinic_name} footer={footer} language={language}>
        <BlockNotice lang={lang} blockLang={qLang} />
        <div lang={qLang} className="animate-rise rounded-2xl border border-line bg-card p-6 shadow-card sm:p-8">
          {partLabel ? <p className="text-xs font-semibold uppercase tracking-wide text-grove">{partLabel}</p> : null}
          <h1 ref={headingRef} tabIndex={-1} className="mt-1 font-display text-xl font-bold text-ink outline-none">
            {t(qLang, 'submit.title')}
          </h1>
          <p className="mt-2 text-[15px] text-ink-2">{t(qLang, 'submit.body')}</p>
          {saveState === 'failed' ? (
            <p role="alert" className="mt-4 flex items-center gap-2 rounded-xl bg-warn-wash p-3 text-sm text-warn">
              <CloudOff className="h-4 w-4 shrink-0" /> {t(qLang, 'submit.failed')}
            </p>
          ) : null}
          <Button className="mt-6 h-12 w-full text-base" onClick={submit} disabled={busy || !scoredDone(q)}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {t(qLang, 'submit.send')}
          </Button>
        </div>
        {flags.support ? <div className="mt-4">{support}</div> : null}
        {withdrawDialog}
      </Shell>
    );
  }

  // phase.kind === 'question'
  if (!item) return null;
  const answeredScored = q.instrument.items.slice(0, itemIndex).filter((i) => i.scored).length;
  const progress = Math.round((answeredScored / scoredCount) * 100);
  const questionId = `q-${item.id}`;

  return (
    <Shell clinic={state.clinic_name} footer={footer} language={language}>
      <div lang={qLang} className="flex flex-1 flex-col">
        <BlockNotice lang={lang} blockLang={qLang} />
        <div className="mb-5">
          <div className="flex items-center justify-between text-sm font-semibold text-ink-2">
            <span aria-live="polite">
              {item.scored ? t(qLang, 'question.of', { n: item.number, total: scoredCount }) : t(qLang, 'question.last')}
            </span>
            <span className="text-xs text-muted">{partLabel ?? title.title}</span>
          </div>
          <div
            className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200"
            role="progressbar"
            aria-label={t(qLang, 'question.progress')}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
          >
            <div className="h-full rounded-full bg-grove transition-[width] duration-300" style={{ width: `${progress}%` }} />
          </div>
        </div>

        {cardAbove ? <div className="mb-4">{support}</div> : null}

        <div key={item.id} className="animate-rise rounded-2xl border border-line bg-card p-5 shadow-card sm:p-7">
          {item.scored ? <p className="text-sm text-muted">{q.instrument.instructions}</p> : null}
          <h1
            id={questionId}
            ref={headingRef}
            tabIndex={-1}
            className="mt-2 font-display text-[21px] font-bold leading-snug tracking-tight text-ink outline-none sm:text-[23px]"
          >
            {item.text}
          </h1>

          <div role="radiogroup" aria-labelledby={questionId} className="mt-5 space-y-2.5">
            {options.map((o, idx) => {
              const on = selected === o.value;
              const tabbable = selected === null ? idx === 0 : on;
              return (
                <button
                  key={o.value}
                  id={`opt-${idx}`}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  tabIndex={tabbable ? 0 : -1}
                  onClick={() => setSelected(o.value)}
                  onKeyDown={(e) => onOptionKey(e, idx)}
                  className={cn(
                    'flex min-h-14 w-full cursor-pointer items-center gap-3 rounded-xl border-2 px-4 py-3 text-left text-[16px] font-semibold transition-colors',
                    on ? 'border-grove bg-grove-wash text-ink' : 'border-line bg-card text-ink-2 hover:border-slate-300',
                  )}
                >
                  <span
                    aria-hidden="true"
                    className={cn(
                      'grid h-6 w-6 shrink-0 place-items-center rounded-full border-2',
                      on ? 'border-grove bg-grove text-white' : 'border-slate-300',
                    )}
                  >
                    {on ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : null}
                  </span>
                  {o.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* The optional question has two buttons. Kept at the bottom of a phone they
            covered its first answers, so there they follow the answers instead. */}
        <div
          data-testid="question-buttons"
          className={cn(
            '-mx-4 mt-auto bg-gradient-to-t from-canvas via-canvas to-canvas/0 px-4 pb-2 pt-6',
            item.scored && 'sticky bottom-0',
          )}
        >
          <Button className="h-12 w-full text-base" disabled={selected === null} onClick={() => answer(selected)}>
            {itemIndex + 1 >= q.instrument.items.length ? t(qLang, 'question.finish') : t(qLang, 'question.next')}
          </Button>
          {!item.scored ? (
            <Button variant="ghost" className="mt-2 h-12 w-full" onClick={() => answer(null)}>
              {t(qLang, 'question.skip')}
            </Button>
          ) : null}
          <p className="mt-2 h-5 text-center text-xs text-muted" aria-live="polite">
            {saveState === 'saving'
              ? t(qLang, 'save.saving')
              : saveState === 'retrying'
                ? t(qLang, 'save.retrying')
                : saveState === 'idle' && itemIndex > 0
                  ? t(qLang, 'save.done')
                  : ''}
          </p>
        </div>
        {q.instrument.licence_note ? (
          <p data-testid="licence-note" className="mt-2 text-center text-[11px] leading-snug text-muted">
            {q.instrument.licence_note}
          </p>
        ) : null}
        {/* Scored questions: below the sticky buttons, so they never cover it. */}
        {flags.support && !cardAbove ? <div className="mt-4">{support}</div> : null}
      </div>
      {withdrawDialog}
    </Shell>
  );
}
