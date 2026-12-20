'use client';

import React from 'react';
import { LogOut } from 'lucide-react';
import { TwoStepSetup } from '../../features/account/TwoStepPieces';
import { useAuthStore } from '../../store';
import { asset, redirectToHubLogin } from '../../lib/hub';
import { takeDestination } from '../../lib/after-password-change';

/**
 * AUTH-b: the clinic asks this person for two-step sign-in and it is not on
 * yet. Shown instead of the whole CRM (AuthGuard), like the forced password
 * screen, until it is on.
 */
export function ForceTwoStepSetup() {
  const clinicName = useAuthStore((s) => s.clinic?.name ?? null);
  const logout = useAuthStore((s) => s.logout);
  const setRequired = useAuthStore((s) => s.setTwoStepSetupRequired);

  const signOut = () => {
    logout();
    if (!redirectToHubLogin({ keepNext: false })) window.location.replace(asset('/login'));
  };

  return (
    <div className="flex min-h-screen items-start justify-center bg-canvas p-4 sm:items-center sm:p-8" data-testid="force-two-step-setup">
      <div className="w-full max-w-md rounded-2xl border border-line bg-card p-5 shadow-card sm:p-8">
        <span className="mb-5 grid h-11 w-11 place-items-center overflow-hidden rounded-xl bg-white p-1.5 shadow-card">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
        </span>
        <h1 className="font-display text-2xl font-bold tracking-tight text-ink">Set up two-step sign-in</h1>
        <p className="mt-1.5 text-sm text-muted">
          {clinicName ?? 'Your clinic'} asks staff to enter a code from a phone app after the password. It takes about two minutes.
        </p>
        <div className="mt-6">
          <TwoStepSetup
            onDone={() => {
              setRequired(false);
              // The tool the person came for (kept at sign-in), once setup is done.
              const next = takeDestination();
              if (next) window.location.replace(next);
            }}
          />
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
