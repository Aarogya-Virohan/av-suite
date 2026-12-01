'use client';

import React, { useEffect, useState } from 'react';
import { Check, Copy, KeyRound } from 'lucide-react';
import { Button } from '@/components/ui/brand';

/**
 * Shows a temporary password exactly once (D-045). The password lives only in
 * the `password` prop of the parent's state; the parent clears it in
 * `onClose`. Nothing here writes it to storage, the URL, a toast or the log.
 *
 * Escape and a click outside do NOT close it: the only way out is the
 * "I have saved it" button, so the password cannot vanish by accident.
 */
export function TempPasswordModal({
  title,
  who,
  password,
  onClose,
}: {
  title: string;
  /** Who the password is for (an email address). */
  who: string;
  password: string;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState<'yes' | 'failed' | null>(null);

  useEffect(() => {
    document.body.style.overflow = 'hidden';
    document.getElementById('temp-password-done')?.focus();
    return () => {
      document.body.style.overflow = 'auto';
    };
  }, []);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(password);
      setCopied('yes');
    } catch {
      // Clipboard blocked (older browser, insecure page): select the text so Ctrl+C works.
      const node = document.getElementById('temp-password-value');
      if (node) {
        const range = document.createRange();
        range.selectNodeContents(node);
        const selection = window.getSelection();
        selection?.removeAllRanges();
        selection?.addRange(range);
      }
      setCopied('failed');
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-midnight/60 p-3 backdrop-blur-xs sm:items-center sm:p-6">
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="temp-password-title"
        aria-describedby="temp-password-help"
        data-testid="temp-password-modal"
        className="w-full max-w-md space-y-5 rounded-2xl border border-line bg-card p-5 shadow-2xl sm:p-6"
      >
        <div className="flex items-start gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-[10px] bg-grove-wash text-grove">
            <KeyRound className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <h2 id="temp-password-title" className="font-display text-lg font-bold text-ink">
              {title}
            </h2>
            <p className="mt-0.5 break-all text-xs text-muted">{who}</p>
          </div>
        </div>

        <div>
          <p className="mb-1.5 text-xs font-semibold text-ink-2">Temporary password</p>
          <div className="flex items-stretch gap-2">
            <code
              id="temp-password-value"
              data-testid="temp-password-value"
              className="min-w-0 flex-1 select-all break-all rounded-[10px] border border-line bg-canvas px-3 py-3 font-mono text-base font-semibold tracking-wide text-ink"
            >
              {password}
            </code>
            <Button type="button" variant="secondary" onClick={copy} className="h-auto shrink-0 px-3.5" aria-label="Copy password">
              {copied === 'yes' ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
              <span>{copied === 'yes' ? 'Copied' : 'Copy'}</span>
            </Button>
          </div>
          <p role="status" className="mt-1.5 min-h-4 text-xs font-medium text-muted">
            {copied === 'yes' ? 'Copied to the clipboard.' : copied === 'failed' ? 'Could not copy. The password is selected, press Ctrl+C or long-press to copy.' : ''}
          </p>
        </div>

        <p id="temp-password-help" className="rounded-xl border border-line bg-canvas p-3.5 text-xs leading-relaxed text-ink-2">
          This password is shown only once and is not stored anywhere. Give it to the person yourself. They must set their own password at
          first sign-in. If it is lost, use Reset owner password to make a new one.
        </p>

        <Button id="temp-password-done" type="button" className="h-11 w-full" onClick={onClose}>
          I have saved it
        </Button>
      </div>
    </div>
  );
}
