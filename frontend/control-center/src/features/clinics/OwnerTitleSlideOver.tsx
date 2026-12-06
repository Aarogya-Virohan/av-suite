'use client';

import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { SlideOver } from '@/components/ui/SlideOver';
import { Button, FieldLabel, inputClass } from '@/components/ui/brand';
import { errorMessage } from '@/lib/platform-api/errors';
import { NAME_PREFIXES, type NamePrefix } from '@/lib/platform-api/types';
import { useSetOwnerTitle } from './hooks';

/** Set or clear the title shown with the clinic owner's name. */
export function OwnerTitleSlideOver({
  clinicId,
  ownerName,
  currentTitle,
  isOpen,
  onClose,
}: {
  clinicId: string;
  ownerName: string | null | undefined;
  currentTitle: NamePrefix | null | undefined;
  isOpen: boolean;
  onClose: () => void;
}) {
  const save = useSetOwnerTitle(clinicId);
  const [value, setValue] = useState<string>('');

  useEffect(() => {
    if (isOpen) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setValue(currentTitle ?? '');
      save.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, currentTitle]);

  return (
    <SlideOver isOpen={isOpen} onClose={save.isPending ? () => undefined : onClose} title="Owner title" subtitle={ownerName ?? undefined}>
      <form
        className="space-y-5"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(
            { name_prefix: (value || null) as NamePrefix | null },
            {
              onSuccess: () => {
                toast.success('Owner title saved');
                onClose();
              },
            },
          );
        }}
      >
        <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-ink-2">
          The title is shown with the owner&apos;s name in the clinic app and here. It does not change the doctor name printed on reports.
        </p>
        <div>
          <FieldLabel htmlFor="owner-title">Title</FieldLabel>
          <select id="owner-title" value={value} onChange={(e) => setValue(e.target.value)} className={inputClass}>
            <option value="">None</option>
            {NAME_PREFIXES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </div>
        {save.isError ? (
          <p role="alert" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-sm font-medium text-danger">
            {errorMessage(save.error)}
          </p>
        ) : null}
        <div className="flex flex-col-reverse gap-2.5 border-t border-line pt-5 sm:flex-row sm:justify-end">
          <Button type="button" variant="secondary" onClick={onClose} disabled={save.isPending} className="h-11 sm:h-10">
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending} className="h-11 sm:h-10">
            {save.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Save title
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
