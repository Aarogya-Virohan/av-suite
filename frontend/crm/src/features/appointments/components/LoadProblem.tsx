import React from 'react';
import { Button, Card } from '../../../components/ui/brand';

/** A list that could not be loaded: never an empty list or a 0. */
export function LoadProblem({ what, busy, onRetry }: { what: string; busy: boolean; onRetry: () => void }) {
  return (
    <Card className="space-y-3 p-8 text-center" role="alert">
      <p className="text-sm text-danger">Could not load {what}.</p>
      <Button type="button" variant="secondary" disabled={busy} onClick={onRetry}>
        Try again
      </Button>
    </Card>
  );
}
