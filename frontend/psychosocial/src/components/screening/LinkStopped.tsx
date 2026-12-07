'use client';

import { useState, type RefObject } from 'react';
import { CheckCircle2, Clock, Loader2 } from 'lucide-react';
import { ApiError, publicApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { Button } from '@/components/ui/brand';

/**
 * The patient's page once a screener link has stopped working and the answers
 * were not sent: ask the clinic for it to work again. Nothing about the
 * patient or their answers is shown.
 */
export function LinkStopped({
  token,
  requested,
  headingRef,
  onReload,
  onError,
}: {
  token: string;
  /** A request is already waiting for the clinic. */
  requested: boolean;
  headingRef: RefObject<HTMLHeadingElement | null>;
  onReload: () => void;
  /** The link is in another state now (submitted, closed): show that page. */
  onError: (err: unknown) => void;
}) {
  const [sent, setSent] = useState(requested);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function ask() {
    setBusy(true);
    setProblem(null);
    try {
      await publicApi.post(`/screener/${token}/request-link`);
      setSent(true);
    } catch (err) {
      const code = err instanceof ApiError ? err.code : null;
      if (code === 'LINK_STILL_ACTIVE') onReload();
      else if (code === 'ALREADY_COMPLETED' || code === 'LINK_CANCELLED' || code === 'LINK_NOT_FOUND' || code === 'SCREENING_UNAVAILABLE') onError(err);
      else if (code === 'RATE_LIMITED') setProblem('Please wait a few minutes, then try again.');
      else setProblem('We could not send your request. Please check your internet connection and try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="animate-rise rounded-2xl border border-line bg-card p-6 text-center shadow-card sm:p-8">
      <span className={cn('mx-auto grid h-12 w-12 place-items-center rounded-full', sent ? 'bg-grove-wash text-grove' : 'bg-warn-wash text-warn')}>
        {sent ? <CheckCircle2 className="h-6 w-6" aria-hidden="true" /> : <Clock className="h-6 w-6" aria-hidden="true" />}
      </span>
      <h1 ref={headingRef} tabIndex={-1} className="mt-4 font-display text-xl font-bold text-ink outline-none">
        {sent ? 'Your request has been sent' : 'This link is no longer active'}
      </h1>
      <p className="mt-2 text-[15px] leading-relaxed text-ink-2">
        {sent
          ? 'The clinic will look at it soon. Once they approve it, this same link will work for another 24 hours.'
          : 'You can ask the clinic for a new one.'}
      </p>
      {problem ? (
        <p role="alert" className="mt-4 rounded-xl bg-warn-wash p-3 text-sm text-warn">
          {problem}
        </p>
      ) : null}
      {sent ? (
        <Button variant="secondary" className="mt-6 h-12 px-6" onClick={onReload}>
          Check again
        </Button>
      ) : (
        <Button className="mt-6 h-12 w-full text-base sm:w-auto sm:px-8" onClick={ask} disabled={busy}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
          Ask for a new link
        </Button>
      )}
    </div>
  );
}
