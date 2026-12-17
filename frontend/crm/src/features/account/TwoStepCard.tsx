'use client';

import React, { useState } from 'react';
import { Loader2, Smartphone } from 'lucide-react';
import { Button, Card } from '../../components/ui/brand';
import { formatDate } from './two-step-date';
import { CodeInput, ErrorNote, RecoveryCodes, TwoStepSetup, inputClass } from './TwoStepPieces';
import { useDisableTwoStep, useNewRecoveryCodes, useTwoStepStatus, type ConfirmInput } from './two-step';

type Mode = 'idle' | 'setup' | 'off' | 'codes';

/** Password plus a code (or, to turn off, a recovery code). */
function ConfirmForm({
  allowRecovery,
  submitLabel,
  pending,
  error,
  onSubmit,
  onCancel,
}: {
  allowRecovery: boolean;
  submitLabel: string;
  pending: boolean;
  error: unknown;
  onSubmit: (input: ConfirmInput) => void;
  onCancel: () => void;
}) {
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);
  const ready = !!password && (useRecovery ? code.trim().length >= 8 : code.length === 6);
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(useRecovery ? { password, recovery_code: code.trim() } : { password, code });
      }}
    >
      <div>
        <label htmlFor="two-step-confirm-password" className="mb-1.5 block text-xs font-semibold text-ink-2">
          Your password
        </label>
        <input
          id="two-step-confirm-password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className={inputClass}
        />
      </div>
      <div>
        <label htmlFor="two-step-confirm-code" className="mb-1.5 block text-xs font-semibold text-ink-2">
          {useRecovery ? 'Recovery code' : 'Code from your authenticator app'}
        </label>
        {useRecovery ? (
          <input
            id="two-step-confirm-code"
            autoComplete="off"
            placeholder="XXXXX-XXXXX"
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase().slice(0, 20))}
            className={inputClass}
          />
        ) : (
          <CodeInput id="two-step-confirm-code" value={code} onChange={setCode} />
        )}
        {allowRecovery ? (
          <button
            type="button"
            onClick={() => {
              setUseRecovery(!useRecovery);
              setCode('');
            }}
            className="mt-2 min-h-10 cursor-pointer text-xs font-semibold text-grove hover:text-grove-hover"
          >
            {useRecovery ? 'Use a code from the app' : 'Use a recovery code'}
          </button>
        ) : null}
      </div>
      <ErrorNote error={error} />
      <div className="flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
        <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={onCancel} disabled={pending}>
          Cancel
        </Button>
        <Button type="submit" className="h-11 sm:h-10" disabled={!ready || pending}>
          {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}

/** Settings > My account: two-step sign-in on or off, and new recovery codes. */
export function TwoStepCard() {
  const status = useTwoStepStatus();
  const disable = useDisableTwoStep();
  const newCodes = useNewRecoveryCodes();
  const [mode, setMode] = useState<Mode>('idle');
  const [codes, setCodes] = useState<string[] | null>(null);
  const s = status.data;

  const close = () => {
    setMode('idle');
    disable.reset();
    newCodes.reset();
  };

  return (
    <Card className="space-y-5 p-5 sm:p-6" data-testid="two-step-card">
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-grove/10 text-grove">
          <Smartphone className="h-4 w-4" />
        </span>
        <div className="min-w-0">
          <h2 className="font-display text-base font-bold text-ink">Two-step sign-in</h2>
          <p className="mt-0.5 text-xs text-muted">
            After your password, you also enter a code from an app on your phone. Someone who learns your password still cannot sign in.
          </p>
        </div>
      </div>

      {status.isLoading ? (
        <Loader2 className="h-4 w-4 animate-spin text-grove" />
      ) : !s ? (
        <ErrorNote error={status.error ?? new Error('Could not load this setting. Please try again.')} />
      ) : codes ? (
        <RecoveryCodes
          codes={codes}
          onDone={() => {
            setCodes(null);
            close();
          }}
        />
      ) : mode === 'setup' ? (
        <TwoStepSetup onDone={close} onCancel={close} />
      ) : mode === 'off' ? (
        <ConfirmForm
          allowRecovery
          submitLabel="Turn off"
          pending={disable.isPending}
          error={disable.error}
          onSubmit={(input) => disable.mutate(input, { onSuccess: close })}
          onCancel={close}
        />
      ) : mode === 'codes' ? (
        <ConfirmForm
          allowRecovery={false}
          submitLabel="Make new codes"
          pending={newCodes.isPending}
          error={newCodes.error}
          onSubmit={(input) => newCodes.mutate(input, { onSuccess: (list) => setCodes(list) })}
          onCancel={close}
        />
      ) : s.on ? (
        <div className="space-y-4">
          <p className="rounded-xl border border-line bg-canvas p-3 text-sm text-ink-2" data-testid="two-step-on">
            Two-step sign-in is on{s.on_since ? ` since ${formatDate(s.on_since)}` : ''}. Recovery codes left: {s.recovery_codes_left}.
          </p>
          {s.required_here ? (
            <p className="text-xs text-muted">Your clinic asks for two-step sign-in, so it stays on.</p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={() => setMode('codes')}>
              New recovery codes
            </Button>
            {!s.required_here ? (
              <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={() => setMode('off')}>
                Turn off
              </Button>
            ) : null}
          </div>
        </div>
      ) : !s.available ? (
        <p className="rounded-xl border border-line bg-canvas p-3 text-sm text-ink-2">
          Two-step sign-in is not available yet. Your password keeps working as before.
        </p>
      ) : (
        <Button type="button" className="h-11 sm:h-10" onClick={() => setMode('setup')}>
          Turn on two-step sign-in
        </Button>
      )}
    </Card>
  );
}
