'use client';

import React, { useEffect } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { SlideOver } from '@/components/ui/SlideOver';
import { Button, FieldLabel, inputClass } from '@/components/ui/brand';
import { reasonField, REASON_MAX } from '@/components/forms/reason';
import { textareaClass } from '@/components/forms/ReasonActionSlideOver';
import { cn } from '@/lib/cn';
import { errorMessage, isPlatformApiError } from '@/lib/platform-api/errors';
import { CLINIC_CODE_PATTERN } from '@/lib/platform-api/types';
import { useChangeClinicCode } from './hooks';

const schema = z.object({
  code: z.string().trim().toUpperCase().regex(CLINIC_CODE_PATTERN, 'Use 2 to 6 capital letters or digits (A-Z, 0-9).'),
  reason: reasonField,
});
type FormValues = z.infer<typeof schema>;

/**
 * D-047: the code can change only before the clinic's first document. The
 * backend decides (409); its message is shown in full, not replaced by a
 * generic one.
 */
export function ChangeCodeSlideOver({
  clinicId,
  clinicName,
  currentCode,
  isOpen,
  onClose,
}: {
  clinicId: string;
  clinicName: string;
  currentCode: string | null | undefined;
  isOpen: boolean;
  onClose: () => void;
}) {
  const change = useChangeClinicCode(clinicId);
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { code: '', reason: '' } });

  useEffect(() => {
    if (isOpen) {
      reset({ code: currentCode ?? '', reason: '' });
      change.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, reset, currentCode]);

  const codeField = register('code');

  const onSubmit = (values: FormValues) => {
    if (values.code.trim().toUpperCase() === (currentCode ?? '').toUpperCase()) {
      setError('code', { message: 'This is already the clinic code.' });
      return;
    }
    change.mutate(
      { code: values.code.trim().toUpperCase(), reason: values.reason.trim() },
      {
        onSuccess: (clinic) => {
          toast.success(`Clinic code is now ${clinic.code ?? values.code}`);
          onClose();
        },
        onError: (error) => {
          if (isPlatformApiError(error) && error.field === 'code' && error.status === 422) setError('code', { message: error.message });
        },
      },
    );
  };

  const serverError =
    change.isError && !(isPlatformApiError(change.error) && change.error.status === 422 && change.error.field === 'code') ? errorMessage(change.error) : null;

  return (
    <SlideOver isOpen={isOpen} onClose={change.isPending ? () => undefined : onClose} title="Change clinic code" subtitle={clinicName}>
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-5" noValidate>
        <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-ink-2">
          The code starts every Patient ID. It can be changed only until the clinic creates its first document; after that the change is
          refused.
        </p>
        <div>
          <FieldLabel htmlFor="change-code">New code (now {currentCode ?? 'not set'})</FieldLabel>
          <input
            id="change-code"
            {...codeField}
            onChange={(e) => {
              e.target.value = e.target.value.toUpperCase();
              codeField.onChange(e);
            }}
            maxLength={6}
            autoCapitalize="characters"
            autoComplete="off"
            spellCheck={false}
            aria-invalid={!!errors.code}
            className={cn(inputClass, 'max-w-[10rem] font-mono uppercase', errors.code && 'border-danger')}
          />
          {errors.code && <p className="mt-1.5 text-xs font-medium text-danger">{errors.code.message}</p>}
        </div>
        <div>
          <FieldLabel htmlFor="change-code-reason">Reason (required)</FieldLabel>
          <textarea
            id="change-code-reason"
            rows={3}
            maxLength={REASON_MAX}
            placeholder="Why is the code changing? This is saved in the audit log."
            aria-invalid={!!errors.reason}
            {...register('reason')}
            className={cn(textareaClass, errors.reason && 'border-danger')}
          />
          {errors.reason && <p className="mt-1.5 text-xs font-medium text-danger">{errors.reason.message}</p>}
        </div>

        {serverError ? (
          <p role="alert" data-testid="change-code-error" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-sm font-medium text-danger">
            {serverError}
          </p>
        ) : null}

        <div className="flex flex-col-reverse gap-2.5 border-t border-line pt-5 sm:flex-row sm:justify-end">
          <Button type="button" variant="secondary" onClick={onClose} disabled={change.isPending} className="h-11 sm:h-10">
            Cancel
          </Button>
          <Button type="submit" disabled={change.isPending} className="h-11 sm:h-10">
            {change.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Change code
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
