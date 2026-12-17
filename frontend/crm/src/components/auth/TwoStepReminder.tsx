'use client';

import React, { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { Button } from '../ui/brand';
import { TwoStepSetup } from '../../features/account/TwoStepPieces';
import { asset } from '../../lib/hub';

/**
 * AUTH-b round 2, Reminder mode: after sign-in, offer two-step setup. "Later"
 * always works; nothing is blocked and there is no deadline. AuthGuard shows
 * this at most once a day per person in this browser.
 */
export function TwoStepReminder({ onClose }: { onClose: () => void }) {
  const [settingUp, setSettingUp] = useState(false);

  return (
    <div className="flex min-h-screen items-start justify-center bg-canvas p-4 sm:items-center sm:p-8" data-testid="two-step-reminder">
      <div className="w-full max-w-md rounded-2xl border border-line bg-card p-5 shadow-card sm:p-8">
        <span className="mb-5 grid h-11 w-11 place-items-center overflow-hidden rounded-xl bg-white p-1.5 shadow-card">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
        </span>
        <h1 className="font-display text-2xl font-bold tracking-tight text-ink">Protect your account</h1>
        <p className="mt-1.5 text-sm text-muted">
          Add two-step sign-in: after your password, you also enter a code from an app on your phone. It takes about two minutes.
        </p>
        <div className="mt-6">
          {settingUp ? (
            <TwoStepSetup onDone={onClose} onCancel={() => setSettingUp(false)} />
          ) : (
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <Button type="button" className="h-11 sm:flex-1" onClick={() => setSettingUp(true)}>
                <ShieldCheck className="h-4 w-4" />
                Set up now
              </Button>
              <Button type="button" variant="ghost" className="h-11 sm:flex-1" onClick={onClose}>
                Later
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
