'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getStoredToken, isTokenExpired } from '../../lib/auth';
import { useAuthStore } from '../../store';
import { Loader2 } from 'lucide-react';
import { asset, redirectToHubLogin } from '../../lib/hub';
import { ForcePasswordChange } from './ForcePasswordChange';

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const setToken = useAuthStore((s) => s.setToken);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const mustChangePassword = useAuthStore((s) => s.mustChangePassword);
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

  return <>{children}</>;
}
