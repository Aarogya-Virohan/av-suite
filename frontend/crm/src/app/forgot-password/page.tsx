'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, Loader2, Mail } from 'lucide-react';
import { SignInFrame, signInFieldClass } from '../../components/auth/SignInFrame';
import { Button, buttonVariants } from '../../components/ui/brand';
import { apiClient, GENERIC_ERROR_MESSAGE } from '../../lib/api-client';
import { cn } from '../../lib/cn';

/** MAIL-a: ask for a link by email. The answer is the same for every email. */
export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const value = email.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
      setError('Please enter a valid email address');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.post('/auth/password-reset/request', { email: value });
      setSent((res.data?.data ?? res.data)?.message || 'Please check your email.');
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : GENERIC_ERROR_MESSAGE);
    } finally {
      setBusy(false);
    }
  };

  if (sent) {
    return (
      <SignInFrame title="Check your email" intro="The next step is in your inbox.">
        <div className="space-y-5">
          <p role="status" className="rounded-[10px] border border-line bg-card px-4 py-3 text-sm leading-relaxed text-ink-2">
            {sent}
          </p>
          <p className="text-xs leading-relaxed text-muted">
            Nothing after a few minutes? Look in your spam folder, or ask your clinic admin for a new password.
          </p>
          <Link href="/login" className={cn(buttonVariants(), 'h-11 w-full')}>
            Back to sign in
          </Link>
          <button
            type="button"
            onClick={() => setSent(null)}
            className="min-h-10 cursor-pointer text-xs font-semibold text-grove hover:text-grove-hover"
          >
            Use a different email
          </button>
        </div>
      </SignInFrame>
    );
  }

  return (
    <SignInFrame title="Forgot password?" intro="Enter your email and we will send you a link to choose a new one.">
      <form onSubmit={onSubmit} className="space-y-5" noValidate>
        <div>
          <label htmlFor="forgot-email" className="mb-1.5 block text-xs font-semibold text-ink-2">
            Email Address
          </label>
          <div className="relative">
            <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              id="forgot-email"
              type="email"
              autoComplete="email"
              placeholder="you@clinic.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              aria-invalid={!!error}
              aria-describedby={error ? 'forgot-error' : undefined}
              className={cn(signInFieldClass, 'pl-10 pr-4', error && 'border-danger')}
            />
          </div>
          {error && (
            <p id="forgot-error" role="alert" className="mt-1.5 text-xs font-medium text-danger">
              {error}
            </p>
          )}
        </div>
        <Button type="submit" disabled={busy} className="h-11 w-full">
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          <span>{busy ? 'Sending...' : 'Send link'}</span>
        </Button>
        <Link
          href="/login"
          className="flex min-h-10 w-fit items-center gap-1.5 text-xs font-semibold text-muted hover:text-ink"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Back to sign in</span>
        </Link>
      </form>
    </SignInFrame>
  );
}
