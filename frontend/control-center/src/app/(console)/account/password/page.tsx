'use client';

import React, { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Eye, EyeOff, KeyRound, Loader2, Lock, ShieldCheck } from 'lucide-react';
import { Button, Card, PageHeader } from '@/components/ui/brand';
import { cn } from '@/lib/cn';
import { errorMessage, isPlatformApiError } from '@/lib/platform-api/errors';
import { useChangePassword } from '@/features/auth/hooks';
import { useSession } from '@/store/session';

const MIN_LENGTH = 10;

const schema = z
  .object({
    current_password: z.string().min(1, 'Enter your current password'),
    new_password: z.string().min(MIN_LENGTH, `Use at least ${MIN_LENGTH} characters`),
    confirm_password: z.string().min(1, 'Type the new password again'),
    mfa_code: z.string().trim().regex(/^\d{6}$/, 'Enter the 6-digit code from your authenticator app'),
  })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ['confirm_password'],
    message: 'The two passwords do not match',
  });
type FormValues = z.infer<typeof schema>;
type FieldName = keyof FormValues;
const SERVER_FIELDS: FieldName[] = ['current_password', 'new_password', 'mfa_code'];

const fieldClass =
  'h-11 w-full rounded-[10px] border border-line bg-card pl-10 text-sm text-ink placeholder:text-slate-400 transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15';

export default function ChangePasswordPage() {
  const forced = useSession((s) => !!s.operator?.must_change_password);
  const change = useChangePassword();
  const [formError, setFormError] = useState<string | null>(null);
  const [shown, setShown] = useState<Record<'current_password' | 'new_password' | 'confirm_password', boolean>>({
    current_password: false,
    new_password: false,
    confirm_password: false,
  });
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = (values: FormValues) => {
    setFormError(null);
    change.mutate(
      { current_password: values.current_password, new_password: values.new_password, mfa_code: values.mfa_code },
      {
        onSuccess: () => reset(),
        onError: (error) => {
          const message = errorMessage(error);
          const field = isPlatformApiError(error) ? (error.field as FieldName | null) : null;
          if (field && SERVER_FIELDS.includes(field)) setError(field, { message });
          else setFormError(message);
        },
      },
    );
  };

  const passwordField = (name: 'current_password' | 'new_password' | 'confirm_password', label: string, autoComplete: string, hint?: string) => (
    <div>
      <label htmlFor={`pw-${name}`} className="mb-1.5 block text-xs font-semibold text-ink-2">
        {label}
      </label>
      <div className="relative">
        <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <input
          id={`pw-${name}`}
          {...register(name)}
          type={shown[name] ? 'text' : 'password'}
          autoComplete={autoComplete}
          aria-invalid={!!errors[name]}
          aria-describedby={hint ? `pw-${name}-hint` : undefined}
          className={cn(fieldClass, 'pr-11', errors[name] && 'border-danger')}
        />
        <button
          type="button"
          onClick={() => setShown((v) => ({ ...v, [name]: !v[name] }))}
          className="absolute right-3 top-1/2 -translate-y-1/2 cursor-pointer text-slate-400 transition-colors hover:text-ink"
          aria-label={shown[name] ? 'Hide password' : 'Show password'}
        >
          {shown[name] ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
      {hint && !errors[name] ? (
        <p id={`pw-${name}-hint`} className="mt-1.5 text-xs text-muted">
          {hint}
        </p>
      ) : null}
      {errors[name] && <p className="mt-1.5 text-xs font-medium text-danger">{errors[name]?.message}</p>}
    </div>
  );

  return (
    <div className="mx-auto w-full max-w-lg space-y-6">
      <PageHeader
        title={forced ? 'Choose your password' : 'Change password'}
        subtitle={
          forced
            ? 'Your account was set up with a starter password. Please choose your own to continue.'
            : 'Choose a new password for your account. You will be signed out on your other devices.'
        }
      />

      <Card className="p-5 sm:p-6">
        {formError ? (
          <p role="alert" className="mb-5 rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
            {formError}
          </p>
        ) : null}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5" noValidate>
          {passwordField('current_password', forced ? 'Starter password' : 'Current password', 'current-password')}
          {passwordField('new_password', 'New password', 'new-password', `At least ${MIN_LENGTH} characters. It cannot be your email address.`)}
          {passwordField('confirm_password', 'Confirm new password', 'new-password')}

          <div>
            <label htmlFor="pw-mfa-code" className="mb-1.5 block text-xs font-semibold text-ink-2">
              6-digit code
            </label>
            <div className="relative">
              <KeyRound className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                id="pw-mfa-code"
                {...register('mfa_code')}
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                placeholder="123456"
                aria-invalid={!!errors.mfa_code}
                aria-describedby="pw-mfa-code-hint"
                className={cn(fieldClass, 'pr-4 font-mono tracking-[0.3em]', errors.mfa_code && 'border-danger')}
              />
            </div>
            {errors.mfa_code ? (
              <p className="mt-1.5 text-xs font-medium text-danger">{errors.mfa_code.message}</p>
            ) : (
              <p id="pw-mfa-code-hint" className="mt-1.5 flex items-start gap-1.5 text-xs text-muted">
                <ShieldCheck className="mt-px h-3.5 w-3.5 shrink-0" />
                <span>Use the current code from your authenticator app. If you just signed in, wait for the next one.</span>
              </p>
            )}
          </div>

          <Button type="submit" disabled={change.isPending} className="h-11 w-full">
            {change.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Updating...</span>
              </>
            ) : (
              <span>Update password</span>
            )}
          </Button>
        </form>
      </Card>
    </div>
  );
}
