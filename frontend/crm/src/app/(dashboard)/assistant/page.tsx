'use client';

import React from 'react';
import { AppShell } from '../../../components/layout/AppShell';
import { usePermissionSubscription } from '../../../config/permissions';
import { assistantAccessState } from '../../../features/assistant/api';
import { useAetherStatus } from '../../../features/assistant/useAetherStatus';
import {
  AssistantChat,
  AssistantNoAccessState,
  AssistantUnavailableState,
} from '../../../features/assistant/components/AssistantChat';
import { useAuthStore } from '../../../store';

export default function AssistantPage() {
  usePermissionSubscription();
  const capabilities = useAuthStore((s) => s.capabilities);
  const { available } = useAetherStatus();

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
