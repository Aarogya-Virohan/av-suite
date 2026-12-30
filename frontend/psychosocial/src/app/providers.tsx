'use client';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { Toaster } from 'sonner';
import { ApiError } from '@/lib/api';
import { SuspendedScreen } from '@/components/SuspendedScreen';

const TOAST_TOP = 84;

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            refetchOnWindowFocus: true,
            retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      {children}
      {/* Below the top bar, so a message never covers the CRM link or the menu button. */}
      <Toaster position="top-right" offset={{ top: TOAST_TOP }} mobileOffset={{ top: TOAST_TOP }} richColors closeButton />
      <SuspendedScreen />
    </QueryClientProvider>
  );
}
