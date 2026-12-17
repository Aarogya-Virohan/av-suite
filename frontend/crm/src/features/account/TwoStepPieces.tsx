'use client';

import React, { useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { Check, Copy, Download, Loader2 } from 'lucide-react';
import { Button } from '../../components/ui/brand';
import { cn } from '../../lib/cn';
import { useAuthStore } from '../../store';
import { cleanCode, groupKey, recoveryCodesFrom, recoveryCodesText, useEnableTwoStep, useStartSetup } from './two-step';

export const inputClass =
  'h-11 w-full rounded-[10px] border border-line bg-card px-3 text-sm text-ink placeholder:text-slate-400 transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15';

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
      {error instanceof Error ? error.message : 'Something went wrong. Please try again.'}
    </p>
  );
}

export function CodeInput({
  id,
  value,
  onChange,
  autoFocus,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
  autoFocus?: boolean;
}) {
  return (
    <input
      id={id}
      inputMode="numeric"
      autoComplete="one-time-code"
      placeholder="123456"
      autoFocus={autoFocus}
      value={value}
      onChange={(e) => onChange(cleanCode(e.target.value))}
      className={cn(inputClass, 'text-center font-mono text-lg tracking-[0.3em]')}
    />
  );
}

/** The recovery codes, shown once, with copy and download, and a tick before going on. */
export function RecoveryCodes({ codes, onDone, doneLabel = 'Done' }: { codes: string[]; onDone: () => void; doneLabel?: string }) {
  const email = useAuthStore((s) => s.email);
  const [copied, setCopied] = useState(false);
  const [saved, setSaved] = useState(false);
  const text = recoveryCodesText(codes, email);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'av-suite-recovery-codes.txt';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4" data-testid="recovery-codes">
      <p className="text-sm text-ink-2">
        If you lose your phone, each of these codes lets you sign in once. They are shown only now. Keep them somewhere safe, away from
        your phone.
      </p>
      <ul className="grid grid-cols-2 gap-2 rounded-xl border border-line bg-canvas p-3 font-mono text-sm text-ink">
        {codes.map((c) => (
          <li key={c} className="text-center">
            {c}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={copy}>
          {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
          {copied ? 'Copied' : 'Copy'}
        </Button>
        <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={download}>
          <Download className="h-4 w-4" />
          Download
        </Button>
      </div>
      <label className="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm text-ink-2">
        <input type="checkbox" className="h-4 w-4" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
        I have saved these codes
      </label>
      <Button type="button" className="h-11 w-full sm:w-auto" disabled={!saved} onClick={onDone}>
        {doneLabel}
      </Button>
    </div>
  );
}

/** Password, then the QR and key, then the first code, then the recovery codes. */
export function TwoStepSetup({ onDone, onCancel }: { onDone: () => void; onCancel?: () => void }) {
  const start = useStartSetup();
  const enable = useEnableTwoStep();
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState<{ key: string; qr_text: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);

  if (codes) return <RecoveryCodes codes={codes} onDone={onDone} />;

  if (!setup) {
    return (
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          start.mutate(password, {
            onSuccess: (data) => {
              setPassword('');
              setSetup({ key: data.key, qr_text: data.qr_text });
            },
          });
        }}
      >
        <p className="text-sm text-ink-2">
          You will need an authenticator app on your phone, such as Google Authenticator or Microsoft Authenticator.
        </p>
        <div>
          <label htmlFor="two-step-password" className="mb-1.5 block text-xs font-semibold text-ink-2">
            Your password
          </label>
          <input
            id="two-step-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className={inputClass}
          />
        </div>
        <ErrorNote error={start.error} />
        <div className="flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
          {onCancel ? (
            <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={onCancel}>
              Cancel
            </Button>
          ) : null}
          <Button type="submit" className="h-11 sm:h-10" disabled={!password || start.isPending}>
            {start.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Continue
          </Button>
        </div>
      </form>
    );
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        enable.mutate(code, { onSuccess: (body) => setCodes(recoveryCodesFrom(body)) });
      }}
    >
      <ol className="list-decimal space-y-1.5 pl-5 text-sm text-ink-2">
        <li>Open your authenticator app and add an account.</li>
        <li>Scan this picture, or type the key below.</li>
        <li>Enter the 6-digit code the app shows.</li>
      </ol>
      <div className="flex justify-center rounded-xl border border-line bg-white p-4">
        <QRCodeSVG value={setup.qr_text} size={176} level="M" aria-label="Picture to scan with your authenticator app" />
      </div>
      <div>
        <p className="mb-1 text-xs font-semibold text-ink-2">Key to type by hand</p>
        <p className="break-all rounded-[10px] border border-line bg-canvas px-3 py-2 font-mono text-sm text-ink" data-testid="two-step-key">
          {groupKey(setup.key)}
        </p>
      </div>
      <div>
        <label htmlFor="two-step-first-code" className="mb-1.5 block text-xs font-semibold text-ink-2">
          Code from the app
        </label>
        <CodeInput id="two-step-first-code" value={code} onChange={setCode} />
      </div>
      <ErrorNote error={enable.error} />
      <div className="flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
        {onCancel ? (
          <Button type="button" variant="ghost" className="h-11 sm:h-10" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
        <Button type="submit" className="h-11 sm:h-10" disabled={code.length !== 6 || enable.isPending}>
          {enable.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Turn on
        </Button>
      </div>
    </form>
  );
}
