'use client';

import React, { useState } from 'react';
import { Loader2, Smartphone } from 'lucide-react';
import { toast } from 'sonner';
import { ReasonActionSlideOver } from '@/components/forms/ReasonActionSlideOver';
import { Badge, Card, CardHeader } from '@/components/ui/brand';
import { errorMessage } from '@/lib/platform-api/errors';
import type { ClinicTwoStepPerson } from '@/lib/platform-api/types';
import { useClinicTwoStep, useResetUserTwoStep } from './hooks';

const POLICY_TEXT = {
  optional: 'Each person decides',
  admins: 'Admins must use it',
  everyone: 'Everyone must use it',
} as const;

const ROLE_TEXT: Record<string, string> = { admin: 'Admin', therapist: 'Therapist', front_desk: 'Front Desk' };

/**
 * AUTH-b: clinic staff who lost the phone with their authenticator app.
 * AV support turns two-step sign-in off for them, with a reason. Staff only:
 * patients are never listed.
 */
export function TwoStepPanel({ clinicId, clinicName }: { clinicId: string; clinicName: string }) {
  const query = useClinicTwoStep(clinicId, true);
  const reset = useResetUserTwoStep(clinicId);
  const [target, setTarget] = useState<ClinicTwoStepPerson | null>(null);
  const data = query.data;

  return (
    <Card className="overflow-hidden" data-testid="two-step-panel">
      <div className="p-5 pb-3">
        <CardHeader
          title="Two-step sign-in"
          action={data ? <span className="text-xs text-muted">Clinic setting: {POLICY_TEXT[data.clinic_policy] ?? data.clinic_policy}</span> : null}
        />
      </div>
      {query.isLoading ? (
        <div className="flex justify-center p-6">
          <Loader2 className="h-5 w-5 animate-spin text-grove" />
        </div>
      ) : query.isError ? (
        <p className="px-5 pb-5 text-sm text-muted">{errorMessage(query.error)}</p>
      ) : !data || data.people.length === 0 ? (
        <p className="px-5 pb-5 text-sm text-muted">No staff accounts.</p>
      ) : (
        <ul className="divide-y divide-line border-t border-line">
          {data.people.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-ink">{p.name || p.email}</p>
                <p className="truncate text-xs text-muted">
                  {p.email} · {ROLE_TEXT[p.role] ?? p.role}
                </p>
              </div>
              <Badge tone={p.on ? 'ok' : 'neutral'}>{p.on ? 'On' : 'Off'}</Badge>
              {p.on ? (
                <button
                  type="button"
                  onClick={() => setTarget(p)}
                  className="inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-card px-3 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas"
                >
                  <Smartphone className="h-3.5 w-3.5" />
                  Reset two-step login
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      <ReasonActionSlideOver
        isOpen={!!target}
        onClose={() => {
          setTarget(null);
          reset.reset();
        }}
        title="Reset two-step login"
        subtitle={target ? `${target.email} · ${clinicName}` : clinicName}
        description={
          <>
            Use this only after you have confirmed who is asking, for example on a call with the clinic admin. Two-step sign-in is turned
            off for this person and they are signed out on every device. Their password does not change.
          </>
        }
        confirmLabel="Reset two-step login"
        isPending={reset.isPending}
        serverError={reset.isError ? errorMessage(reset.error) : null}
        onConfirm={(reason) => {
          if (!target) return;
          reset.mutate(
            { userId: target.id, reason: reason.trim() },
            {
              onSuccess: (r) => {
                toast.success(r.was_on ? `Two-step sign-in is off for ${target.email}.` : `Two-step sign-in was already off for ${target.email}.`);
                setTarget(null);
              },
            },
          );
        }}
      />
    </Card>
  );
}
