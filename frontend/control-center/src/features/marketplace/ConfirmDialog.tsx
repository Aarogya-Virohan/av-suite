'use client';

import React, { useEffect, useId, useRef } from 'react';
import { Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/brand';

/** A calm yes / no question. Focus starts on the answer that changes nothing and returns afterwards. */
export function ConfirmDialog({
  title,
  text,
  confirmLabel,
  cancelLabel,
  pending = false,
  onConfirm,
  onCancel,
}: {
  title: string;
  text: string;
  confirmLabel: string;
  cancelLabel: string;
  pending?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const box = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    // The browser's own modal: keeps the focus inside, above any slide-over.
    const dialog = box.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={box}
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-text`}
      onCancel={(e) => {
        e.preventDefault();
        if (!pending) onCancel();
      }}
      // The browser may close the dialog on a second Escape by itself.
      onClose={(e) => {
        if (!e.currentTarget.open) onCancel();
      }}
      // A slide-over behind this also listens for Escape.
      onKeyDown={(e) => e.key === 'Escape' && e.nativeEvent.stopPropagation()}
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-2xl border border-line bg-card p-6 text-ink shadow-2xl backdrop:bg-midnight/55"
    >
      <h2 id={`${id}-title`} className="font-display text-lg font-bold">
        {title}
      </h2>
      <p id={`${id}-text`} className="mt-2 text-sm text-ink-2">
        {text}
      </p>
      <div className="mt-6 flex flex-wrap justify-end gap-2.5">
        <Button type="button" variant="secondary" autoFocus onClick={onCancel} disabled={pending}>
          {cancelLabel}
        </Button>
        <Button type="button" onClick={onConfirm} disabled={pending}>
          {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  );
}
