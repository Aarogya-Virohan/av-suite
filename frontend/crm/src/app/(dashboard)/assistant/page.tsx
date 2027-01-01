'use client';

import React, { useEffect, useState } from 'react';
import { AppShell } from '../../../components/layout/AppShell';
import { usePermissionSubscription } from '../../../config/permissions';
import { assistantAccessState, fetchAetherStatus } from '../../../features/assistant/api';
import {
  AssistantChat,
  AssistantNoAccessState,
  AssistantUnavailableState,
} from '../../../features/assistant/components/AssistantChat';
import { useAuthStore } from '../../../store';

export default function AssistantPage() {
  usePermissionSubscription();
  const capabilities = useAuthStore((s) => s.capabilities);
  const [available, setAvailable] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchAetherStatus()
      .then((status) => {
        if (!cancelled) setAvailable(Boolean(status.available));
      })
      .catch(() => {
        // Keep available unknown so the page shows unavailable until the
        // status endpoint can be reached; it will be rechecked on next load.
        if (!cancelled) setAvailable(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const access = assistantAccessState(capabilities, available);

  return (
    <AppShell>
      {access === 'available' ? (
        <AssistantChat />
      ) : access === 'no_access' ? (
        <AssistantNoAccessState />
      ) : (
        <AssistantUnavailableState />
      )}
    </AppShell>
  );
}
