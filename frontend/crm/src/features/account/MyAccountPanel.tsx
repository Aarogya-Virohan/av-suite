'use client';

import React from 'react';
import { ShieldCheck } from 'lucide-react';
import { Card } from '../../components/ui/brand';
import { PASSWORD_MIN_LENGTH } from '../../lib/password';
import { useAuthStore } from '../../store';
import { ChangePasswordForm } from './ChangePasswordForm';
import { TwoStepCard } from './TwoStepCard';

/** Settings > My account (D-045): who is signed in and the change-password form. */
export function MyAccountPanel() {
  const email = useAuthStore((s) => s.email);
  const userName = useAuthStore((s) => s.userName);
  return (
    <div className="grid max-w-5xl gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
      <Card className="space-y-5 p-5 sm:p-6">
        <div>
          <h2 className="font-display text-base font-bold text-ink">Change password</h2>
          {email ? (
            <p className="mt-0.5 break-all text-xs text-muted">
              Signed in as{' '}
              {userName ? (
                <>
                  <span className="font-semibold text-ink-2">{userName}</span> ·{' '}
                </>
              ) : null}
              <span className="font-semibold text-ink-2">{email}</span>
            </p>
          ) : null}
        </div>
        <ChangePasswordForm />
      </Card>
      <aside className="space-y-2 text-xs leading-relaxed text-muted lg:row-span-2">
        <p className="flex items-center gap-2 font-semibold uppercase tracking-[0.08em]">
          <ShieldCheck className="h-4 w-4 text-grove" /> Good to know
        </p>
        <ul className="list-disc space-y-1.5 pl-4">
          <li>Your login ID is your own email. Do not share your password with anyone.</li>
          <li>Use at least {PASSWORD_MIN_LENGTH} characters, different from your email and your old password.</li>
          <li>After a change, you stay signed in here and every other device is signed out.</li>
          <li>If you forget it, ask your clinic admin to reset it. The admin gives you a temporary password that you change at first sign-in.</li>
        </ul>
      </aside>
      <TwoStepCard />
    </div>
  );
}
