'use client';

import React from 'react';
import { LogOut } from 'lucide-react';
import { ChangePasswordForm } from '../../features/account/ChangePasswordForm';
import { useAuthStore } from '../../store';
import { asset, redirectToHubLogin } from '../../lib/hub';

/**
 * D-045: first sign-in with a temporary password. Shown instead of the whole
 * CRM (AuthGuard) until the person has chosen their own password; no menu, no
 * pages, only this form and "Sign out".
 */
export function ForcePasswordChange() {
  const email = useAuthStore((s) => s.email);
  const logout = useAuthStore((s) => s.logout);

  const signOut = () => {
    logout();
    if (!redirectToHubLogin({ keepNext: false })) window.location.replace(asset('/login'));
  };

  return (
    <div className="flex min-h-screen items-start justify-center bg-canvas p-4 sm:items-center sm:p-8" data-testid="force-password-change">
      <div className="w-full max-w-md rounded-2xl border border-line bg-card p-5 shadow-card sm:p-8">
        <span className="mb-5 grid h-11 w-11 place-items-center overflow-hidden rounded-xl bg-white p-1.5 shadow-card">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
        </span>
        <h1 className="font-display text-2xl font-bold tracking-tight text-ink">Choose your own password</h1>
        <p className="mt-1.5 text-sm text-muted">
          You signed in with a temporary password{email ? ` for ${email}` : ''}. Set a password only you know to continue.
        </p>
        <div className="mt-6">
          <ChangePasswordForm forced />
        </div>
        <button
          type="button"
          onClick={signOut}
          className="mt-6 inline-flex min-h-11 cursor-pointer items-center gap-2 text-xs font-semibold text-muted transition-colors hover:text-ink"
        >
          <LogOut className="h-3.5 w-3.5" />
          <span>Sign out</span>
        </button>
      </div>
    </div>
  );
}
