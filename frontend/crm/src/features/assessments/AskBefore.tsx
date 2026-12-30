'use client';

import React, { useEffect, useId } from 'react';
import { Button } from '../../components/ui/brand';

/** Small question before text is lost. The safe button has the focus; Escape means no. */
export function AskBefore({
  title,
  text,
  keep,
  go,
  onKeep,
  onGo,
}: {
  title: string;
  text: string;
  keep: string;
  go: string;
  onKeep: () => void;
  onGo: () => void;
}) {
  const id = useId();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onKeep();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onKeep]);
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-midnight/55 p-4">
      <div role="alertdialog" aria-modal="true" aria-labelledby={`${id}-t`} aria-describedby={`${id}-d`} className="w-full max-w-sm space-y-4 rounded-2xl border border-line bg-card p-5 shadow-2xl">
        <h2 id={`${id}-t`} className="font-display text-base font-bold text-ink">
          {title}
        </h2>
        <p id={`${id}-d`} className="text-sm text-ink-2">
          {text}
        </p>
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onGo}>
            {go}
          </Button>
          <Button type="button" autoFocus onClick={onKeep}>
            {keep}
          </Button>
        </div>
      </div>
    </div>
  );
}
