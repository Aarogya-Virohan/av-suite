'use client';

import React, { useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { KeyRound, Loader2, Smartphone } from 'lucide-react';
import { Badge, Button, Card } from '../../components/ui/brand';
import { CodeInput, ErrorNote, RecoveryCodes, TwoStepSetup, inputClass } from './TwoStepPieces';
import {
  groupKey,
  noteRecoveryCodeUsed,
  recoveryCodesFrom,
  useNewPhoneFinish,
  useNewPhoneStart,
  useNewRecoveryCodes,
  useTwoStepStatus,
  type ConfirmInput,
} from './two-step';

type Mode = 'idle' | 'setup' | 'codes' | 'phone';

/** Password plus a code from the app (or, where allowed, a recovery code). */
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
  const ready = !!password && (useRecovery ? code.trim().length >= 10 : code.length === 6);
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

/**
 * Move two-step sign-in to a new phone. The old phone keeps working until the
 * new phone's first code is accepted.
 */
function NewPhone({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const start = useNewPhoneStart();
  const finish = useNewPhoneFinish();
  const [setup, setSetup] = useState<{ key: string; qr_text: string; setup_token: string } | null>(null);
  const [code, setCode] = useState('');
  const [codes, setCodes] = useState<string[] | null>(null);

  if (codes) return <RecoveryCodes codes={codes} onDone={onDone} />;

  if (!setup) {
    return (
      <div className="space-y-3" data-testid="new-phone-confirm">
        <p className="text-sm text-ink-2">First confirm it is you, with a code from your current phone or a recovery code.</p>
        <ConfirmForm
          allowRecovery
          submitLabel="Continue"
          pending={start.isPending}
          error={start.error}
          onSubmit={(input) => start.mutate(input, { onSuccess: setSetup })}
          onCancel={onCancel}
        />
      </div>
    );
  }

  return (
    <form
      className="space-y-4"
      data-testid="new-phone-scan"
      onSubmit={(e) => {
        e.preventDefault();
        finish.mutate(
          { setup_token: setup.setup_token, code },
          {
            onSuccess: (body) => {
              noteRecoveryCodeUsed(false);
              setCodes(recoveryCodesFrom(body));
            },
          },
        );
      }}
    >
      <ol className="list-decimal space-y-1.5 pl-5 text-sm text-ink-2">
        <li>On the new phone, open your authenticator app and add an account.</li>
        <li>Scan this picture, or type the key below.</li>
        <li>Enter the 6-digit code the new phone shows.</li>
      </ol>
      <div className="flex justify-center rounded-xl border border-line bg-white p-4">
        <QRCodeSVG value={setup.qr_text} size={176} level="M" aria-label="Picture to scan with your authenticator app" />
      </div>
      <div>
        <p className="mb-1 text-xs font-semibold text-ink-2">Key to type by hand</p>
        <p className="break-all rounded-[10px] border border-line bg-canvas px-3 py-2 font-mono text-sm text-ink">{groupKey(setup.key)}</p>
      </div>
      <div>
        <label htmlFor="new-phone-code" className="mb-1.5 block text-xs font-semibold text-ink-2">
          Code from the new phone
        </label>
        <CodeInput id="new-phone-code" value={code} onChange={setCode} />
      </div>
      <p className="text-xs text-muted">Your current phone keeps working until this code is accepted.</p>
      <ErrorNote error={finish.error} />
      <div className="flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
        <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={onCancel} disabled={finish.isPending}>
          Cancel
        </Button>
        <Button type="submit" className="h-11 sm:h-10" disabled={code.length !== 6 || finish.isPending}>
          {finish.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Use this phone
        </Button>
      </div>
    </form>
  );
}

function Row({ icon, title, text, action }: { icon: React.ReactNode; title: string; text: string; action: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 items-start gap-3">
        <span className="mt-0.5 text-muted">{icon}</span>
        <div className="min-w-0">
          <p className="text-sm font-semibold text-ink">{title}</p>
          <p className="text-xs text-muted">{text}</p>
        </div>
      </div>
      <div className="shrink-0">{action}</div>
    </div>
  );
}

/** Settings > My account: two-step sign-in. Once on, it stays on; it can move to a new phone. */
export function TwoStepCard() {
  const status = useTwoStepStatus();
  const newCodes = useNewRecoveryCodes();
  const [mode, setMode] = useState<Mode>('idle');
  const [codes, setCodes] = useState<string[] | null>(null);
  const s = status.data;

  const close = () => {
    setMode('idle');
    setCodes(null);
    newCodes.reset();
  };

  let body: React.ReactNode;
  if (status.isLoading) body = <Loader2 className="h-4 w-4 animate-spin text-grove" />;
  else if (!s) body = <ErrorNote error={status.error ?? new Error('Could not load this setting. Please try again.')} />;
  else if (codes) body = <RecoveryCodes codes={codes} onDone={close} />;
  else if (mode === 'setup') body = <TwoStepSetup onDone={close} onCancel={close} />;
  else if (mode === 'phone') body = <NewPhone onDone={close} onCancel={close} />;
  else if (mode === 'codes')
    body = (
      <ConfirmForm
        allowRecovery={false}
        submitLabel="Get new codes"
        pending={newCodes.isPending}
        error={newCodes.error}
        onSubmit={(input) => newCodes.mutate(input, { onSuccess: (list) => setCodes(list) })}
        onCancel={close}
      />
    );
  else if (s.on)
    body = (
      <div>
        {s.recovery_codes_low ? (
          <p className="mb-1 rounded-[10px] border border-warn/20 bg-warn-wash px-3 py-2.5 text-xs font-medium text-warn" data-testid="codes-low">
            You are running low on recovery codes. Get a new set.
          </p>
        ) : null}
        <div className="divide-y divide-line">
          <Row
            icon={<KeyRound className="h-4 w-4" />}
            title="Recovery codes"
            text="Use one if you do not have your phone."
            action={
              <Button type="button" variant="ghost" className="h-11 w-full sm:h-9 sm:w-auto" onClick={() => setMode('codes')}>
                Get new codes
              </Button>
            }
          />
          <Row
            icon={<Smartphone className="h-4 w-4" />}
            title="Phone"
            text="The authenticator app that gives your sign-in codes."
            action={
              <Button type="button" variant="ghost" className="h-11 w-full sm:h-9 sm:w-auto" onClick={() => setMode('phone')}>
                Set up on a new phone
              </Button>
            }
          />
        </div>
      </div>
    );
  else if (!s.available)
    body = (
      <p className="rounded-xl border border-line bg-canvas p-3 text-sm text-ink-2">
        Two-step sign-in is not available yet. Your password keeps working as before.
      </p>
    );
  else
    body = (
      <Button type="button" className="h-11 sm:h-10" onClick={() => setMode('setup')}>
        Set up two-step sign-in
      </Button>
    );

  return (
    <Card className="space-y-4 p-5 sm:p-6" data-testid="two-step-card">
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-grove/10 text-grove">
          <Smartphone className="h-4 w-4" />
        </span>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-display text-base font-bold text-ink">Two-step sign-in</h2>
            {s?.on ? <Badge tone="ok">On</Badge> : null}
          </div>
          <p className="mt-0.5 text-xs text-muted">
            After your password, you also enter a code from an app on your phone. Someone who learns your password still cannot sign in.
          </p>
        </div>
      </div>
      {body}
    </Card>
  );
}
