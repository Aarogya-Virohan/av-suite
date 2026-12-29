'use client';

import React from 'react';
import { RotateCcw } from 'lucide-react';
import { Button } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';

interface LoadState {
  data: unknown;
  isFetching: boolean;
}

/**
 * Nothing on the screen and nothing on its way: the load failed (or the device
 * is offline). With older rows still there this is false and they stay.
 */
export const loadFailed = (query: LoadState) => query.data === undefined && !query.isFetching;

/** "Could not load <things>." with a way to try again, in the place of the list. */
export function LoadError({ things, onRetry, className }: { things: string; onRetry: () => unknown; className?: string }) {
  return (
    <div
      role="alert"
      className={cn('flex flex-col items-center gap-3 rounded-2xl border border-line bg-card p-8 text-center text-sm text-ink-2', className)}
    >
      <p>Could not load {things}.</p>
      <Button type="button" variant="secondary" onClick={() => void onRetry()}>
        <RotateCcw className="h-4 w-4" aria-hidden="true" />
        <span>Try again</span>
      </Button>
    </div>
  );
}
