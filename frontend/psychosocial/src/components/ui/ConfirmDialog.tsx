'use client';

import { useEffect, useId, useRef, type ReactNode } from 'react';
import { Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/brand';

/**
 * Asks before something that cannot simply be taken back. It says what will
 * happen, the safe button has the focus, and when the action fails it stays
 * open and says so.
 */
export function ConfirmDialog({
  title,
  children,
  keepLabel,
  confirmLabel,
  busy,
  error,
  onConfirm,
  onClose,
}: {
  title: string;
  children: ReactNode;
  keepLabel: string;
  confirmLabel: string;
  busy: boolean;
  error?: string | null;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const keep = useRef<HTMLButtonElement>(null);

  // Focus goes to the safe button, and back to where it was afterwards.
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    keep.current?.focus();
    return () => before?.focus?.();
  }, []);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape' && !busy) onClose();
    if (e.key !== 'Tab') return;
    const buttons = [...(box.current?.querySelectorAll<HTMLButtonElement>('button:not([disabled])') ?? [])];
    const edge = e.shiftKey ? buttons[0] : buttons[buttons.length - 1];
    if (buttons.length === 0 || document.activeElement === edge) {
      e.preventDefault();
      (e.shiftKey ? buttons[buttons.length - 1] : buttons[0])?.focus();
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-midnight/55 p-4 text-left" onKeyDown={onKeyDown}>
      <div
        ref={box}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        aria-describedby={`${id}-body`}
        className="max-h-full w-full max-w-md overflow-y-auto rounded-2xl bg-card p-6 shadow-2xl"
      >
        <h2 id={`${id}-title`} className="font-display text-lg font-bold text-ink">
          {title}
        </h2>
        <div id={`${id}-body`} className="mt-2 text-sm text-ink-2 [overflow-wrap:anywhere]">
          {children}
        </div>
        {error ? (
          <p role="alert" className="mt-4 rounded-[10px] bg-danger-wash px-3 py-2 text-sm text-danger">
            {error}
          </p>
        ) : null}
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <Button ref={keep} type="button" variant="secondary" onClick={onClose} disabled={busy}>
            {keepLabel}
          </Button>
          <Button
            type="button"
            variant="secondary"
            className="border-danger bg-danger text-white hover:border-danger hover:bg-danger/90"
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
