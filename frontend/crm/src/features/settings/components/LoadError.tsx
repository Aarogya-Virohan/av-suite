'use client';

import React from 'react';
import { Button, Card } from '../../../components/ui/brand';

/** Shown instead of a list or form that could not be loaded; never an empty list. */
export function LoadError({ what, onRetry, busy }: { what: string; onRetry: () => void; busy?: boolean }) {
  return (
    <Card className="flex flex-col items-center gap-3 px-5 py-10 text-center">
      <p role="alert" className="text-sm text-ink">
        Could not load {what}.
      </p>
      <Button type="button" variant="secondary" onClick={onRetry} disabled={busy}>
        {busy ? 'Loading...' : 'Try again'}
      </Button>
    </Card>
  );
}
