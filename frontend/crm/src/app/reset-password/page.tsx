'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Check, Circle, Eye, EyeOff, Loader2, Lock } from 'lucide-react';
import { SignInFrame, signInFieldClass } from '../../components/auth/SignInFrame';
import { Button, buttonVariants } from '../../components/ui/brand';
import { takeTokenFromAddress } from '../../features/account/password-reset';
import { apiClient, apiErrorCode, GENERIC_ERROR_MESSAGE } from '../../lib/api-client';
import { cn } from '../../lib/cn';
import { passwordHints } from '../../lib/password';
import { useAuthStore } from '../../store';

const NO_LINK_MESSAGE = 'Please open the link from your email again, or ask for a new one.';

/**
 * MAIL-a: choose a new password with the link from the email. The token is
 * kept in memory only. Opening the page calls nothing, so a mail scanner that
 * opens the link does not use it up.
 */
export default function ResetPasswordPage() {
  const router = useRouter();
  const token = useRef<string | null>(null);
  const [state, setState] = useState<'reading' | 'form' | 'no-link'>('reading');
  const [linkMessage, setLinkMessage] = useState(NO_LINK_MESSAGE);
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const read = () => {
      const found = takeTokenFromAddress();
      if (found) token.current = found;
      setState(token.current ? 'form' : 'no-link');
    };
    read();
    // A second link opened in the same tab changes only the part after the #.
    window.addEventListener('hashchange', read);
    return () => window.removeEventListener('hashchange', read);
  }, []);

  // The email of the account is not known here; the server checks that rule.
  const hints = passwordHints(next, {})
    .filter((h) => h.id === 'length' || h.id === 'bytes')
    .map((h) => (next.length === 0 ? { ...h, ok: false } : h));
  const mismatch = repeat.length > 0 && repeat !== next;
  const canSubmit = next.trim().length > 0 && hints.every((h) => h.ok) && repeat === next && !busy;

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit || !token.current) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient.post('/auth/password-reset/confirm', { token: token.current, new_password: next });
      token.current = null;
      // Whoever was signed in on this browser is signed out, for every tool.
      useAuthStore.getState().logout();
      router.replace('/login?reset=1');
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : GENERIC_ERROR_MESSAGE;
      if (apiErrorCode(err) === 'RESET_LINK_INVALID') {
        token.current = null;
        setNext('');
        setRepeat('');
        setLinkMessage(message);
        setState('no-link');
      } else {
        setError(message);
      }
      setBusy(false);
    }
  };

  if (state === 'reading') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-grove">
        <Loader2 className="h-6 w-6 animate-spin" aria-label="Loading" />
      </div>
    );
  }

  if (state === 'no-link') {
    return (
      <SignInFrame title="Ask for a new link" intro="Each link works once, for a short time.">
        <div className="space-y-5">
          <p role="status" className="rounded-[10px] border border-line bg-card px-4 py-3 text-sm leading-relaxed text-ink-2">
            {linkMessage}
          </p>
          <Link href="/forgot-password" className={cn(buttonVariants(), 'h-11 w-full')}>
            Send a new link
          </Link>
          <Link href="/login" className="flex min-h-10 w-fit items-center text-xs font-semibold text-muted hover:text-ink">
            Back to sign in
          </Link>
        </div>
      </SignInFrame>
    );
  }

  const fieldType = show ? 'text' : 'password';

  return (
    <SignInFrame title="Choose a new password" intro="You will sign in with it on every device.">
      <form onSubmit={onSubmit} className="space-y-5" noValidate>
        <div>
          <label htmlFor="reset-new" className="mb-1.5 block text-xs font-semibold text-ink-2">
            New password
          </label>
          <div className="relative">
            <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              id="reset-new"
              type={fieldType}
              value={next}
              onChange={(e) => setNext(e.target.value)}
              autoComplete="new-password"
              aria-describedby="reset-hints"
              className={cn(signInFieldClass, 'pl-10 pr-12')}
            />
            <button
              type="button"
              onClick={() => setShow((v) => !v)}
              aria-label={show ? 'Hide passwords' : 'Show passwords'}
              className="absolute right-0.5 top-1/2 grid h-10 w-10 -translate-y-1/2 cursor-pointer place-items-center rounded-lg text-slate-400 transition-colors hover:text-ink"
            >
              {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          <ul id="reset-hints" className="mt-2 space-y-1" aria-live="polite">
            {hints.map((h) => (
              <li key={h.id} className={cn('flex items-start gap-2 text-xs', h.ok ? 'text-ok' : 'text-muted')}>
                {h.ok ? <Check className="mt-0.5 h-3.5 w-3.5 shrink-0" /> : <Circle className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
                <span>{h.text}</span>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <label htmlFor="reset-repeat" className="mb-1.5 block text-xs font-semibold text-ink-2">
            Repeat new password
          </label>
          <div className="relative">
            <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              id="reset-repeat"
              type={fieldType}
              value={repeat}
              onChange={(e) => setRepeat(e.target.value)}
              autoComplete="new-password"
              aria-invalid={mismatch}
              className={cn(signInFieldClass, 'pl-10 pr-4', mismatch && 'border-danger')}
            />
          </div>
          {mismatch && <p className="mt-1.5 text-xs font-medium text-danger">The two passwords do not match.</p>}
        </div>

        {error && (
          <p role="alert" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
            {error}
          </p>
        )}

        <Button type="submit" disabled={!canSubmit} className="h-11 w-full">
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          <span>{busy ? 'Saving...' : 'Save new password'}</span>
        </Button>
      </form>
    </SignInFrame>
  );
}
