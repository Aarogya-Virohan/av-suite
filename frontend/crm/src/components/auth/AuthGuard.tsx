'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getStoredToken, isTokenExpired } from '../../lib/auth';
import { useAuthStore } from '../../store';
import { Loader2 } from 'lucide-react';
import { asset, redirectToHubLogin } from '../../lib/hub';
import { ForcePasswordChange } from './ForcePasswordChange';
import { ForceTwoStepSetup } from './ForceTwoStepSetup';
import { apiClient } from '../../lib/api-client';

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const setToken = useAuthStore((s) => s.setToken);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const mustChangePassword = useAuthStore((s) => s.mustChangePassword);
  const twoStepSetupRequired = useAuthStore((s) => s.twoStepSetupRequired);
  const [isChecking, setIsChecking] = useState(true);

  const checkAuth = React.useCallback(async () => {
    const token = getStoredToken();

    if (!token || isTokenExpired(token)) {
      setIsChecking(true);
      useAuthStore.getState().logout();
      if (!redirectToHubLogin()) window.location.replace(asset('/login'));
      return false;
    }

    setToken(token);
    await useAuthStore.getState().fetchMe();
    // AUTH-b: after a reload the login answer is gone; ask whether the clinic needs setup first.
    if (!useAuthStore.getState().mustChangePassword) {
      try {
        const res = await apiClient.get('/two-step');
        const required = (res.data?.data ?? res.data)?.setup_required;
        if (typeof required === 'boolean') useAuthStore.getState().setTwoStepSetupRequired(required);
      } catch {
        // An older backend has no such route: nothing to set up.
      }
    }
    setIsChecking(false);
    return true;
  }, [router, setToken]);

  useEffect(() => {
    checkAuth();

    const handlePageShow = () => {
      checkAuth();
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

  return <>{children}</>;
}
