'use client';

import React from 'react';
import { Loader2 } from 'lucide-react';
import { AuthGuard } from '../../components/auth/AuthGuard';
import { HomeShell } from '../../components/home/HomeShell';
import { HomeTiles } from '../../components/home/HomeTiles';
import { UpdatesBox } from '../../components/home/UpdatesBox';
import { AddTools } from '../../components/home/AddTools';
import { PageHeader } from '../../components/ui/brand';
import { useAuthStore } from '../../store';
import { useEnabledProducts } from '../../features/hub/tools';
import { homeTiles } from '../../features/hub/home';

function HomeContent() {
  const capabilities = useAuthStore((s) => s.capabilities);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const { data: enabledProducts, isPending, isError } = useEnabledProducts(isAuthenticated);
  // Wait until the plan is known (or the request failed) so tiles do not flicker.
  const known = !isPending || isError;
  const tiles = homeTiles(enabledProducts, capabilities);

  return (
    <HomeShell>
      <PageHeader title="Home" subtitle="Your clinic's tools" />
      {known ? (
        <HomeTiles tiles={tiles} />
      ) : (
        <div className="flex h-32 items-center justify-center">
          <Loader2 className="h-6 w-6 animate-spin text-grove" />
        </div>
      )}
      <UpdatesBox />
      <AddTools enabled={isAuthenticated} />
    </HomeShell>
  );
}

export default function HomePage() {
  return (
    <AuthGuard>
      <HomeContent />
    </AuthGuard>
  );
}
