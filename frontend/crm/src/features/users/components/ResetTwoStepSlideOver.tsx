'use client';

import React from 'react';
import { Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { SlideOver } from '../../../components/ui/SlideOver';
import { Button } from '../../../components/ui/brand';
import { useResetColleagueTwoStep } from '../../account/two-step';
import type { User } from '../../../types/api';

/** AUTH-b: a colleague lost their phone. Turn two-step sign-in off for them. */
export function ResetTwoStepSlideOver({ user, onClose }: { user: User | null; onClose: () => void }) {
  const reset = useResetColleagueTwoStep();
  const name = user ? `${user.first_name} ${user.last_name}` : '';

  const close = () => {
    reset.reset();
    onClose();
  };

  return (
    <SlideOver isOpen={!!user} onClose={reset.isPending ? () => undefined : close} title="Reset two-step login" subtitle={name}>
      <div className="space-y-5">
        <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-ink-2">
          Use this when {name || 'this person'} has lost the phone with the authenticator app. Two-step sign-in is turned off for them and
          they are signed out on every device. Their password does not change. If your clinic asks for two-step sign-in, they set it up
          again at the next sign-in.
        </p>
        {reset.isError ? (
          <p role="alert" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
            {reset.error instanceof Error ? reset.error.message : 'Could not reset two-step sign-in.'}
          </p>
        ) : null}
        <div className="flex flex-col-reverse gap-2.5 border-t border-line pt-5 sm:flex-row sm:justify-end">
          <Button type="button" variant="ghost" className="h-11 sm:h-10" disabled={reset.isPending} onClick={close}>
            Cancel
          </Button>
          <Button
            type="button"
            className="h-11 sm:h-10"
            disabled={reset.isPending || !user}
            onClick={() => {
              if (!user) return;
              reset.mutate(user.id, {
                onSuccess: (data) => {
                  toast.success(data.was_on ? `Two-step sign-in is now off for ${name}.` : `Two-step sign-in was already off for ${name}.`);
                  close();
                },
              });
            }}
          >
            {reset.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Reset two-step login
          </Button>
        </div>
      </div>
    </SlideOver>
  );
}
