'use client';

import React, { useState } from 'react';
import { Check, Circle, Eye, EyeOff, Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { Button, FieldLabel, inputClass } from '../../components/ui/brand';
import { cn } from '../../lib/cn';
import { passwordAcceptable, passwordHints } from '../../lib/password';
import { useAuthStore } from '../../store';
import { useChangePassword } from './api';

/**
 * Change-password form, used by the forced screen (temporary password) and by
 * Settings > My account. `forced` only changes the wording of the current
 * password field. Passwords live in this component's state and are dropped
 * when it unmounts or after a successful change.
 */
export function ChangePasswordForm({ forced = false, onDone }: { forced?: boolean; onDone?: () => void }) {
  const email = useAuthStore((s) => s.email);
  const change = useChangePassword();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [show, setShow] = useState(false);
  const [touched, setTouched] = useState(false);

  // Nothing typed yet: show every rule as still to do, not as passed.
  const hints = passwordHints(next, { email, current }).map((h) => (next.length === 0 ? { ...h, ok: false } : h));
  const mismatch = confirm.length > 0 && confirm !== next;
  const canSubmit = current.length > 0 && passwordAcceptable(next, { email, current }) && confirm === next && !change.isPending;

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!canSubmit) return;
    change.mutate(
      { current_password: current, new_password: next },
      {
        onSuccess: () => {
          setCurrent('');
          setNext('');
          setConfirm('');
          setTouched(false);
          toast.success('Password changed. Other devices were signed out.');
          onDone?.();
        },
      },
    );
  };

  const fieldType = show ? 'text' : 'password';

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate data-testid="change-password-form">
      <div>
        <FieldLabel htmlFor="cp-current">{forced ? 'Temporary password' : 'Current password'}</FieldLabel>
        <input
          id="cp-current"
          type={fieldType}
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
          autoComplete="current-password"
          className={inputClass}
        />
      </div>

      <div>
        <FieldLabel htmlFor="cp-new">New password</FieldLabel>
        <div className="relative">
          <input
            id="cp-new"
            type={fieldType}
            value={next}
            onChange={(e) => setNext(e.target.value)}
            autoComplete="new-password"
            aria-describedby="cp-hints"
            className={cn(inputClass, 'pr-11')}
          />
          <button
            type="button"
            onClick={() => setShow((v) => !v)}
            aria-label={show ? 'Hide passwords' : 'Show passwords'}
            className="absolute right-1 top-1/2 grid h-9 w-9 -translate-y-1/2 cursor-pointer place-items-center rounded-lg text-slate-400 transition-colors hover:text-ink"
          >
            {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </button>
        </div>
        <ul id="cp-hints" className="mt-2 space-y-1" aria-live="polite">
          {hints.map((h) => (
            <li key={h.id} className={cn('flex items-start gap-2 text-xs', h.ok ? 'text-ok' : touched && next.length > 0 ? 'text-danger' : 'text-muted')}>
              {h.ok ? <Check className="mt-0.5 h-3.5 w-3.5 shrink-0" /> : <Circle className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
              <span>{h.text}</span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <FieldLabel htmlFor="cp-confirm">Repeat new password</FieldLabel>
        <input
          id="cp-confirm"
          type={fieldType}
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          autoComplete="new-password"
          aria-invalid={mismatch}
          className={cn(inputClass, mismatch && 'border-danger')}
        />
        {mismatch && <p className="mt-1.5 text-xs font-medium text-danger">The two passwords do not match.</p>}
      </div>

      {change.isError ? (
        <p role="alert" data-testid="change-password-error" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
          {change.error instanceof Error ? change.error.message : 'Could not change the password.'}
        </p>
      ) : null}

      <Button type="submit" disabled={!canSubmit} className="h-11 w-full sm:w-auto">
        {change.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
        <span>{forced ? 'Set my password' : 'Change password'}</span>
      </Button>
    </form>
  );
}
