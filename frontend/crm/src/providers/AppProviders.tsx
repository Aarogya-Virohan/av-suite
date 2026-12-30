'use client';

import React, { useState, useEffect } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'sonner';
import { useAuthStore } from '../store';
import { SuspendedScreen } from '../components/SuspendedScreen';
import { PwaRegister } from '../components/PwaRegister';

export function AppProviders({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 1000 * 60 * 5, // 5 mins
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      })
  );

  const initializeFromStorage = useAuthStore((s) => s.initializeFromStorage);

  useEffect(() => {
    initializeFromStorage();
  }, [initializeFromStorage]);

  return (
    <QueryClientProvider client={queryClient}>
      {children}
      {/* Centred, and on phones (full width there) below the title bar: a message in the corner
          covered the X of an open window. */}
      <Toaster position="top-center" mobileOffset={{ top: 92 }} richColors />
      <SuspendedScreen />
      <PwaRegister />
    </QueryClientProvider>
  );
}
