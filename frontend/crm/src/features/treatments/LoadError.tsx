import React from 'react';
import { Button, Card } from '../../components/ui/brand';

/** Loading failed: say so and offer another try, never an empty list. */
export function LoadError({ what, onRetry, busy = false }: { what: string; onRetry: () => void; busy?: boolean }) {
  return (
    <Card role="alert" className="flex flex-col items-center gap-3 p-8 text-center text-sm text-ink-2">
      <p>Could not load {what}.</p>
      <Button type="button" variant="secondary" onClick={onRetry} disabled={busy}>
        Try again
      </Button>
    </Card>
  );
}
