'use client';

import React from 'react';
import Link from 'next/link';
import { Loader2, Lock, MessageSquareText } from 'lucide-react';
import { AuthGuard } from '../../components/auth/AuthGuard';
import { HomeShell } from '../../components/home/HomeShell';
import { HomeTiles } from '../../components/home/HomeTiles';
import { UpdatesBox } from '../../components/home/UpdatesBox';
import { AddTools } from '../../components/home/AddTools';
import { Card, PageHeader } from '../../components/ui/brand';
import { useAuthStore } from '../../store';
import { TOOL_STATE_TEXT, useEnabledProducts } from '../../features/hub/tools';
import { crmKnownMissing, homeTiles } from '../../features/hub/home';
import { isAssistantExplicitlyDenied } from '../../features/assistant/api';

function AssistantHubTile({ disabled }: { disabled: boolean }) {
  const body = (
    <>
      <span className="grid h-11 w-11 shrink-0 place-items-center rounded-[12px] bg-grove-wash text-grove">
        <MessageSquareText className="h-5 w-5" strokeWidth={1.8} aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-display text-[15px] font-bold text-ink">Assistant</span>
        <span className="mt-0.5 block text-[13px] text-muted">
          Clinic guidance, research summaries and schedule overview
        </span>
        {disabled && (
          <span className="mt-1.5 flex items-center gap-1 text-xs font-medium text-ink-2">
            <Lock className="h-3 w-3" aria-hidden="true" />
            {TOOL_STATE_TEXT['no-access']}
          </span>
        )}
      </span>
    </>
  );

  if (disabled) {
    return (
      <Card
        data-tool="assistant"
        aria-disabled="true"
        className="flex min-h-[72px] cursor-not-allowed items-center gap-4 p-4 opacity-60"
      >
        {body}
      </Card>
    );
  }

  return (
    <Link
      href="/assistant"
      data-tool="assistant"
      className="flex min-h-[72px] items-center gap-4 rounded-2xl border border-line bg-card p-4 shadow-card transition-colors hover:border-teal-300"
    >
      {body}
    </Link>
  );
}

function HomeContent() {
  const capabilities = useAuthStore((s) => s.capabilities);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const { data: enabledProducts, isPending, isError } = useEnabledProducts(isAuthenticated);
  // Wait until the plan is known (or the request failed) so tiles do not flicker.
  const known = !isPending || isError;
  const tiles = homeTiles(enabledProducts, capabilities);
  const showAssistant = known && !crmKnownMissing(enabledProducts);
  const assistantDenied = isAssistantExplicitlyDenied(capabilities);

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
      {showAssistant && (
        <section aria-labelledby="home-assistant-heading" className="space-y-3">
          <h2 id="home-assistant-heading" className="font-display text-[17px] font-bold text-ink">
            Assistant
          </h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <AssistantHubTile disabled={assistantDenied} />
          </div>
        </section>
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
