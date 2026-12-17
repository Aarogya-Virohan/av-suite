'use client';

import React, { useState } from 'react';
import { Loader2, ShieldCheck } from 'lucide-react';
import { toast } from 'sonner';
import { Button, Card } from '../../components/ui/brand';
import { cn } from '../../lib/cn';
import { ErrorNote } from './TwoStepPieces';
import { POLICY_HINT, POLICY_LABEL, useSetPolicy, useTwoStepStatus, type TwoStepPolicy } from './two-step';

const ORDER: TwoStepPolicy[] = ['optional', 'admins', 'everyone'];

/** Settings > Clinic, admins only: who in this clinic must use two-step sign-in. */
export function TwoStepPolicyCard() {
  const status = useTwoStepStatus();
  const save = useSetPolicy();
  const [picked, setPicked] = useState<TwoStepPolicy | null>(null);
  const s = status.data;
  if (!s || !s.can_change_policy) return null;
  const current = s.clinic_policy;
  const value = picked ?? current;

  return (
    <Card className="max-w-5xl space-y-4 p-5 sm:p-6" data-testid="two-step-policy">
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-grove/10 text-grove">
          <ShieldCheck className="h-4 w-4" />
        </span>
        <div>
          <h2 className="font-display text-base font-bold text-ink">Two-step sign-in for your clinic</h2>
          <p className="mt-0.5 text-xs text-muted">Who must enter a code from a phone app after the password.</p>
        </div>
      </div>
      {!s.available ? (
        <p className="rounded-xl border border-line bg-canvas p-3 text-sm text-ink-2">This setting is not available yet.</p>
      ) : (
        <>
          <div role="radiogroup" className="space-y-2">
            {ORDER.map((p) => (
              <label
                key={p}
                className={cn(
                  'flex min-h-11 cursor-pointer items-start gap-3 rounded-[10px] border px-3.5 py-3',
                  value === p ? 'border-grove bg-grove/5' : 'border-line bg-card',
                )}
              >
                <input
                  type="radio"
                  name="two-step-policy"
                  className="mt-0.5 h-4 w-4"
                  checked={value === p}
                  onChange={() => {
                    setPicked(p);
                    save.reset();
                  }}
                />
                <span>
                  <span className="block text-sm font-semibold text-ink">{POLICY_LABEL[p]}</span>
                  <span className="block text-xs text-muted">{POLICY_HINT[p]}</span>
                </span>
              </label>
            ))}
          </div>
          {!s.on && value !== 'optional' ? (
            <p className="text-xs text-muted">Turn on two-step sign-in for your own account in My account first.</p>
          ) : null}
          <ErrorNote error={save.error} />
          <div className="flex justify-end">
            <Button
              type="button"
              className="h-11 sm:h-10"
              disabled={value === current || save.isPending}
              onClick={() =>
                save.mutate(value, {
                  onSuccess: () => {
                    setPicked(null);
                    toast.success('Saved');
                  },
                })
              }
            >
              {save.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Save
            </Button>
          </div>
        </>
      )}
    </Card>
  );
}
