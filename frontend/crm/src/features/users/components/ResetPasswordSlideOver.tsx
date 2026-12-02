'use client';

import React, { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { TempPasswordModal } from '../../../components/ui/TempPasswordModal';
import { Button } from '../../../components/ui/brand';
import { useResetUserPassword } from '../api';
import type { User } from '../../../types/api';

/**
 * D-045: clinic admin resets a staff member's password. Confirm first, then
 * the new temporary password is shown once. It is held in this component's
 * state only until "I have saved it" and is never put in a toast or storage.
 */
export function ResetPasswordSlideOver({ user, onClose }: { user: User | null; onClose: () => void }) {
  const reset = useResetUserPassword();
  const [issued, setIssued] = useState<{ name: string; email: string; password: string } | null>(null);
  const name = user ? `${user.first_name} ${user.last_name}` : '';

  const close = () => {
    reset.reset();
    onClose();
  };

  return (
    <>
      <SlideOver isOpen={!!user} onClose={reset.isPending ? () => undefined : close} title="Reset password" subtitle={name}>
        <div className="space-y-5">
          <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-ink-2">
            This makes a new temporary password for {name || 'this user'}. It is shown once, here. They are signed out on every device and
            must choose their own password at the next sign-in. Give them the temporary password in person or by phone, not in a shared chat.
          </p>
          {reset.isError ? (
            <p role="alert" data-testid="reset-password-error" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
              {reset.error instanceof Error ? reset.error.message : 'Could not reset the password.'}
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
                  onSuccess: (password) => {
                    setIssued({ name, email: user.email, password });
                    reset.reset();
                    onClose();
                  },
                });
              }}
            >
              {reset.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Make new password
            </Button>
          </div>
        </div>
      </SlideOver>

      {issued ? (
        <TempPasswordModal
          title="New temporary password"
          who={`${issued.name} · ${issued.email}`}
          password={issued.password}
          onClose={() => setIssued(null)}
        />
      ) : null}
    </>
  );
}
