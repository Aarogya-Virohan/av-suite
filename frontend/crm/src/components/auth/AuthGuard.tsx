'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getStoredToken, isTokenExpired, sessionIsOver } from '../../lib/auth';
import { useAuthStore } from '../../store';
import { Loader2 } from 'lucide-react';
import { asset, redirectToHubLogin, rememberPageOwner } from '../../lib/hub';
import { ForcePasswordChange } from './ForcePasswordChange';
import { ForceTwoStepSetup } from './ForceTwoStepSetup';
import { apiClient } from '../../lib/api-client';
import { TwoStepReminder } from './TwoStepReminder';
import {
  markReminderShown,
  noteRecoveryCodeUsed,
  recoveryCodeWasUsed,
  reminderOpen,
  reminderShownToday,
  setReminderOpen,
} from '../../features/account/two-step';

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const setToken = useAuthStore((s) => s.setToken);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const mustChangePassword = useAuthStore((s) => s.mustChangePassword);
  const twoStepSetupRequired = useAuthStore((s) => s.twoStepSetupRequired);
  const [isChecking, setIsChecking] = useState(true);
  // AUTH-b round 2: Reminder mode screen, and the line after a recovery-code sign-in.
  const [showReminder, setShowReminder] = useState(false);
  const [recoveryNote, setRecoveryNote] = useState(false);

  const checkAuth = React.useCallback(async (restored = false) => {
    const token = getStoredToken();

    if (!token || isTokenExpired(token)) {
      // LIVE-D26: after a sign-out the page loses its rights, is drawn anew and comes by here once
      // more. Whoever signed out is already opening the sign-in page; a second address with
      // ?next=<this page> would bring the next person to it. Only a page restored by the Back
      // button has to leave by itself.
      const left = sessionIsOver();
      setIsChecking(true);
      if (left && !restored) return false;
      if (token) rememberPageOwner(token);
      useAuthStore.getState().logout();
      if (!redirectToHubLogin({ keepNext: !left })) window.location.replace(asset('/login'));
      return false;
    }

    setToken(token);
    await useAuthStore.getState().fetchMe();
    // AUTH-b: after a reload the login answer is gone; ask whether the clinic needs setup first.
    if (!useAuthStore.getState().mustChangePassword) {
      try {
        const res = await apiClient.get('/two-step');
        const status = res.data?.data ?? res.data;
        const required = status?.setup_required;
        if (typeof required === 'boolean') useAuthStore.getState().setTwoStepSetupRequired(required);
        // Reminder: once a day per person here, never on the way to another tool (?next=).
        const person = useAuthStore.getState().userId ?? useAuthStore.getState().email;
        const onTheWay = new URLSearchParams(window.location.search).has('next');
        if (status?.reminder === true && person && !onTheWay && !reminderShownToday(person)) {
          markReminderShown(person);
          setReminderOpen(true);
        }
        setShowReminder(status?.reminder === true && !onTheWay && reminderOpen());
      } catch {
        // An older backend has no such route: nothing to set up.
      }
    }
    setRecoveryNote(recoveryCodeWasUsed());
    setIsChecking(false);
    return true;
  }, [router, setToken]);

  useEffect(() => {
    checkAuth();

    const handlePageShow = (e: PageTransitionEvent) => {
      checkAuth(e.persisted);
    };

    window.addEventListener('pageshow', handlePageShow);
    return () => window.removeEventListener('pageshow', handlePageShow);
  }, [checkAuth]);

  if (isChecking || !isAuthenticated) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center">
        <div className="flex items-center gap-3 text-teal-400">
          <Loader2 className="w-6 h-6 animate-spin" />
          <span className="text-sm font-medium">Verifying authentication...</span>
        </div>
      </div>
    );
  }

  // D-045: nothing else in the CRM is usable on a temporary password.
  if (mustChangePassword) return <ForcePasswordChange />;
  // AUTH-b: the clinic asks for two-step sign-in; only its setup is usable until it is on.
  if (twoStepSetupRequired) return <ForceTwoStepSetup />;
  if (showReminder)
    return (
      <TwoStepReminder
        onClose={() => {
          setReminderOpen(false);
          setShowReminder(false);
        }}
      />
    );

  return (
    <>
      {recoveryNote ? (
        <div
          role="status"
          className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-canvas px-4 py-2 text-xs text-ink-2"
          data-testid="recovery-note"
        >
          <span>You signed in with a recovery code.</span>
          <a href={asset('/settings?tab=account')} className="min-h-10 content-center font-semibold text-grove hover:text-grove-hover">
            Set up on a new phone
          </a>
          <button
            type="button"
            onClick={() => {
              noteRecoveryCodeUsed(false);
              setRecoveryNote(false);
            }}
            className="ml-auto min-h-10 cursor-pointer font-semibold text-muted hover:text-ink"
          >
            Close
          </button>
        </div>
      ) : null}
      {children}
    </>
  );
}
