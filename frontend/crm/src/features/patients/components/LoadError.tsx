'use client';

import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { Button, Card } from '../../../components/ui/brand';

/** The server's own sentence for a 403 people can read; the raw access key is never one. */
function noAccessText(error: unknown): string | null {
  const e = error as { message?: string; response?: { status?: number; data?: { detail?: unknown } } } | null;
  if (e?.response?.status !== 403) return null;
  const detail = e.response.data?.detail;
  return typeof detail === 'string' && !detail.includes('capability') ? detail : e.message || null;
}

/** A list that could not be loaded. Never shown as an empty list. */
export function LoadError({ what, error, onRetry }: { what: string; error?: unknown; onRetry: () => void }) {
  const noAccess = noAccessText(error);
  return (
    <Card role="alert" className="flex flex-wrap items-center gap-3 p-4 text-sm text-ink">
      <AlertTriangle className="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <span className="min-w-0 flex-1 font-medium">{noAccess ?? `Could not load ${what}.`}</span>
      {!noAccess && (
        <Button type="button" variant="secondary" onClick={onRetry} className="min-h-10">
          Try again
        </Button>
      )}
    </Card>
  );
}
