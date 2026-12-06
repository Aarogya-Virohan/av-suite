import React from 'react';
import { cn } from '../../lib/cn';

/**
 * A clinic or person name that may be long: wraps to two lines, then ends with
 * an ellipsis. The full name stays in the tooltip and the accessible label.
 * No scrolling or moving text.
 */
export function ClampedName({ name, className }: { name: string; className?: string }) {
  return (
    <span role="group" aria-label={name} title={name} className={cn('block min-w-0', className)}>
      <span className="line-clamp-2 [overflow-wrap:anywhere]">{name}</span>
    </span>
  );
}
