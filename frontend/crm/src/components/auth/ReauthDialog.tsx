'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { apiClient } from '../../lib/api-client';
import { parseJwt, setStoredEmail, setStoredToken } from '../../lib/auth';
import { useAuthStore } from '../../store';
import {
  cleanCode,
  forgetRememberToken,
  loginStepFromError,
  readRememberToken,
} from '../../features/account/two-step';
import { Button } from '../ui/brand';
import { signInFieldClass } from './SignInFrame';

export interface ReauthPerson {
  userId: string;
  clinicId: string;
  email: string;
}

interface LoginAnswer {
  access_token?: string;
  must_change_password?: boolean;
  two_step_setup_required?: boolean;
}

/**
 * BT-B8: the session ended while a page was open. The same person signs in to
 * the same clinic again; the page behind keeps everything that was typed. Two-step
 * sign-in asks for its code here too. "Sign out" leaves the page.
 */
export function ReauthDialog({ person, onDone }: { person: ReauthPerson; onDone: (ok: boolean) => void }) {
  const [password, setPassword] = useState('');
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLFormElement>(null);

  // The form behind closes on Escape and the command bar opens on Ctrl K: not while this is open.
  // The focus stays inside the dialog.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) {
        e.preventDefault();
        e.stopImmediatePropagation();
        return;
      }
      if (e.key !== 'Tab' || !box.current) return;
      const items = Array.from(box.current.querySelectorAll<HTMLElement>('input, button')).filter((el) => !el.hasAttribute('disabled'));
      const first = items[0];
      const last = items[items.length - 1];
      const inside = box.current.contains(document.activeElement);
      if (!inside || (e.shiftKey ? document.activeElement === first : document.activeElement === last)) {
        e.preventDefault();
        (e.shiftKey ? last : first)?.focus();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, []);

  const finish = (body: { data?: LoginAnswer } & LoginAnswer) => {
    const answer = body?.data ?? body;
    const claims = answer?.access_token ? parseJwt(answer.access_token) : null;
    if (!answer?.access_token || claims?.sub !== person.userId || claims?.clinic_id !== person.clinicId) {
      setError('Could not sign in to this clinic. Please try again.');
      setBusy(false);
      return;
    }
    setStoredToken(answer.access_token);
    setStoredEmail(person.email);
    const store = useAuthStore.getState();
    store.setToken(answer.access_token);
    if (typeof answer.must_change_password === 'boolean') store.setMustChangePassword(answer.must_change_password);
    if (typeof answer.two_step_setup_required === 'boolean') store.setTwoStepSetupRequired(answer.two_step_setup_required);
    onDone(true);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    // React hands events of this dialog to forms around it in the tree; this one is not theirs.
    e.stopPropagation();
    if (busy) return;
    if (!challenge && !password) {
      setError('Enter your password.');
      return;
    }
    setBusy(true);
    setError(null);
    const remembered = challenge ? null : readRememberToken(person.email);
    try {
      const res = challenge
        ? await apiClient.post('/auth/login/code', {
            challenge_token: challenge,
            clinic_id: person.clinicId,
            ...(useRecovery ? { recovery_code: code.trim() } : { code }),
          })
        : await apiClient.post('/auth/login', {
            email: person.email,
            password,
            clinic_id: person.clinicId,
            ...(remembered ? { remember_token: remembered } : {}),
          });
      finish(res.data);
    } catch (err) {
      const step = loginStepFromError(err);
      if (step?.code === 'TWO_STEP_CODE_REQUIRED') {
        if (remembered) forgetRememberToken(person.email);
        setChallenge(step.challenge);
      } else {
        if ((err as { apiErrorCode?: string })?.apiErrorCode === 'SIGN_IN_AGAIN') {
          setChallenge(null);
          setPassword('');
        }
        setCode('');
        setError(err instanceof Error ? err.message : 'Sign in failed. Please try again.');
      }
      setBusy(false);
    }
  };

  const ready = !challenge || (useRecovery ? code.trim().length >= 10 : code.length === 6);

  return (
    // The page behind can show patient data and the session is over, so it is covered.
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-midnight/80 p-4 backdrop-blur-xl">
      <form
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-labelledby="reauth-title"
        onSubmit={submit}
        noValidate
        className="max-h-full w-full max-w-sm space-y-4 overflow-y-auto rounded-2xl border border-line bg-card p-6 shadow-2xl"
      >
        <div>
          <h2 id="reauth-title" className="font-display text-lg font-bold text-ink">
            Your session has ended
          </h2>
          <p className="mt-1.5 text-sm text-muted">
            {challenge
              ? useRecovery
                ? 'Enter one of the recovery codes you saved.'
                : 'Enter the 6-digit code from your authenticator app.'
              : 'Enter your password to continue. What you typed on this page is kept.'}
          </p>
        </div>
        <div>
          <p className="text-xs text-muted">Signed in as</p>
          <p className="break-words text-sm font-semibold text-ink">{person.email}</p>
        </div>
        {challenge ? (
          <div>
            <label htmlFor="reauth-code" className="mb-1.5 block text-xs font-semibold text-ink-2">
              {useRecovery ? 'Recovery code' : 'Code'}
            </label>
            <input
              key={useRecovery ? 'recovery' : 'code'}
              id="reauth-code"
              autoFocus
              autoComplete={useRecovery ? 'off' : 'one-time-code'}
              inputMode={useRecovery ? undefined : 'numeric'}
              value={code}
              onChange={(e) => setCode(useRecovery ? e.target.value.toUpperCase().slice(0, 20) : cleanCode(e.target.value))}
              className={`${signInFieldClass} px-3 font-mono`}
            />
            <button
              type="button"
              onClick={() => {
                setUseRecovery(!useRecovery);
                setCode('');
                setError(null);
              }}
              className="mt-1 min-h-10 cursor-pointer text-xs font-semibold text-grove hover:text-grove-hover"
            >
              {useRecovery ? 'Use a code from the app' : 'Use a recovery code'}
            </button>
          </div>
        ) : (
          <div>
            <label htmlFor="reauth-password" className="mb-1.5 block text-xs font-semibold text-ink-2">
              Password
            </label>
            <input
              id="reauth-password"
              autoFocus
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={`${signInFieldClass} px-3`}
            />
          </div>
        )}
        {error ? (
          <p role="alert" className="text-sm font-medium text-danger">
            {error}
          </p>
        ) : null}
        <Button type="submit" disabled={busy || !ready} className="h-11 w-full">
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          <span>{busy ? 'Signing in...' : 'Continue'}</span>
        </Button>
        <button
          type="button"
          onClick={() => onDone(false)}
          disabled={busy}
          className="min-h-10 w-full cursor-pointer text-xs font-semibold text-muted hover:text-ink disabled:opacity-60"
        >
          Sign out. What you typed on this page will be lost.
        </button>
      </form>
    </div>
  );
}
