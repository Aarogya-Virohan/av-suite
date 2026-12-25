'use client';

import React from 'react';
import { AppShell } from '../../../components/layout/AppShell';
import { usePermissionSubscription } from '../../../config/permissions';
import { isAssistantExplicitlyDenied } from '../../../features/assistant/api';
import { AssistantChat, AssistantNoAccessState } from '../../../features/assistant/components/AssistantChat';
import { useAuthStore } from '../../../store';

export default function AssistantPage() {
  usePermissionSubscription();
  const capabilities = useAuthStore((s) => s.capabilities);
  const explicitlyDenied = isAssistantExplicitlyDenied(capabilities);

  return (
    <AppShell>
      {explicitlyDenied ? <AssistantNoAccessState /> : <AssistantChat />}
    </AppShell>
  );
}
