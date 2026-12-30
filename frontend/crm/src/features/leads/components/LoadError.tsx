import React from 'react';
import { AlertCircle, Loader2 } from 'lucide-react';
import { cn } from '../../../lib/cn';
import { Button } from '../../../components/ui/brand';

/** "Could not load leads." with a way to try again. Never shown as an empty list. */
export function LoadError({
  what,
  onRetry,
  retrying = false,
  className,
}: {
  /** What is missing, for example "leads". */
  what: string;
  onRetry: () => void;
  retrying?: boolean;
  className?: string;
}) {
  return (
    <div role="alert" className={cn('flex flex-col items-center justify-center gap-3 px-5 py-10 text-center text-sm text-ink-2', className)}>
      <p className="flex items-center gap-2">
        <AlertCircle className="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
        Could not load {what}.
      </p>
      <Button type="button" variant="secondary" onClick={onRetry} disabled={retrying}>
        {retrying && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
        Try again
      </Button>
    </div>
  );
}
