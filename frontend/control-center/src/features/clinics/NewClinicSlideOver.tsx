'use client';

import React, { useEffect, useState } from 'react';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { SlideOver } from '@/components/ui/SlideOver';
import { PhoneInput } from '@/components/ui/PhoneInput';
import { INVALID_PHONE_MESSAGE, isValidPhone, normalizePhone } from '@/lib/phone';
import { Button, FieldLabel, inputClass } from '@/components/ui/brand';
import { TempPasswordModal } from '@/components/forms/TempPasswordModal';
import { reasonField, REASON_MAX } from '@/components/forms/reason';
import { textareaClass } from '@/components/forms/ReasonActionSlideOver';
import { useProductCatalog } from '@/features/catalog/hooks';
import { useOrganizations } from '@/features/organizations/hooks';
import { cn } from '@/lib/cn';
import { errorMessage, isPlatformApiError } from '@/lib/platform-api/errors';
import { CLIENT_TYPES, CLINIC_CODE_PATTERN, NAME_PREFIXES, PAGE_SIZE_MAX, type ClientType } from '@/lib/platform-api/types';
import { useOnboardClinic } from './hooks';

export const CLIENT_TYPE_LABEL: Record<ClientType, string> = { clinic: 'Clinic', hospital: 'Hospital', home_care: 'Home care' };

const schema = z.object({
  name: z.string().trim().min(1, 'Enter the clinic name').max(255, 'Keep the name under 255 characters'),
  code: z
    .string()
    .trim()
    .toUpperCase()
    .regex(CLINIC_CODE_PATTERN, 'Use 2 to 6 capital letters or digits (A-Z, 0-9).'),
  type: z.enum(CLIENT_TYPES),
  tools: z.array(z.string()),
  name_prefix: z.enum(['', ...NAME_PREFIXES]),
  first_name: z.string().trim().min(1, 'Enter the first name').max(100, 'Keep it under 100 characters'),
  last_name: z.string().trim().min(1, 'Enter the last name').max(100, 'Keep it under 100 characters'),
  email: z.string().trim().min(1, 'Enter the owner email').email('Enter a valid email address').max(255, 'Keep the email under 255 characters'),
  phone: z
    .string()
    .trim()
    .refine((v) => v === '' || isValidPhone(v), { message: INVALID_PHONE_MESSAGE })
    .optional(),
  organization_id: z.string().optional(),
  reason: reasonField,
});
type FormValues = z.infer<typeof schema>;

/** Suggested Patient ID prefix from the clinic name: initials of up to 3 words, or 3 letters of one word. */
export function suggestCode(name: string): string {
  const words = name.match(/[A-Za-z0-9]+/g) ?? [];
  if (words.length === 0) return '';
  const code = words.length === 1 ? words[0].slice(0, 3) : words.slice(0, 3).map((w) => w[0]).join('');
  return code.length < 2 ? '' : code.toUpperCase();
}

const EMPTY: FormValues = {
  name: '',
  code: '',
  type: 'clinic',
  tools: [],
  name_prefix: '',
  first_name: '',
  last_name: '',
  email: '',
  phone: '',
  organization_id: '',
  reason: '',
};

/** Fields the server can point at, mapped to form fields. */
const SERVER_FIELD: Record<string, keyof FormValues> = {
  code: 'code',
  name: 'name',
  owner_email: 'email',
  email: 'email',
  reason: 'reason',
};

/**
 * D-046: the one place a clinic is created. Clinic and owner go in one
 * request. The temporary password in the answer is handed to the modal and
 * cleared when the operator confirms; it never reaches a toast, storage or
 * the query cache.
 */
export function NewClinicSlideOver({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  const create = useOnboardClinic();
  const catalog = useProductCatalog();
  const orgs = useOrganizations({ page_size: PAGE_SIZE_MAX });
  const [issued, setIssued] = useState<{ email: string; ownerName?: string; clinicName: string; password: string } | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    setValue,
    setError,
    getFieldState,
    control,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  const tools = useWatch({ control, name: 'tools' }) ?? [];

  useEffect(() => {
    if (isOpen) {
      reset({ ...EMPTY, tools: catalog.byKey.has('crm') ? ['crm'] : [] });
      create.reset();
    }
    // Only on open. create.reset is stable per mutation instance.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, reset]);

  // CRM is the hub tool, so it is the usual default; once the catalog loads while the form is untouched, tick it.
  useEffect(() => {
    if (isOpen && catalog.byKey.has('crm') && !getFieldState('tools').isDirty && tools.length === 0) setValue('tools', ['crm']);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, catalog.byKey]);

  const nameField = register('name');
  const codeField = register('code');

  const onSubmit = (values: FormValues) => {
    const email = values.email.trim().toLowerCase();
    create.mutate(
      {
        name: values.name.trim(),
        code: values.code.trim().toUpperCase(),
        type: values.type,
        tools: values.tools,
        owner: {
          ...(values.name_prefix ? { name_prefix: values.name_prefix } : {}),
          first_name: values.first_name.trim(),
          last_name: values.last_name.trim(),
          email,
          ...(values.phone?.trim() ? { phone: normalizePhone(values.phone) ?? values.phone.trim() } : {}),
        },
        ...(values.organization_id ? { organization_id: values.organization_id } : {}),
        reason: values.reason.trim(),
      },
      {
        onSuccess: (result) => {
          // The password goes to the modal only. No toast text, no log, no storage.
          setIssued({ email: result.owner.email, ownerName: result.owner.name, clinicName: result.clinic.name, password: result.temp_password });
          create.reset();
          onClose();
        },
        onError: (error) => {
          if (isPlatformApiError(error) && error.field && SERVER_FIELD[error.field]) {
            setError(SERVER_FIELD[error.field], { message: error.message });
          }
        },
      },
    );
  };

  const serverError =
    create.isError && !(isPlatformApiError(create.error) && create.error.field && SERVER_FIELD[create.error.field]) ? errorMessage(create.error) : null;

  const toggleTool = (key: string) =>
    setValue('tools', tools.includes(key) ? tools.filter((k) => k !== key) : [...tools, key], { shouldDirty: true });

  return (
    <>
      <SlideOver isOpen={isOpen} onClose={create.isPending ? () => undefined : onClose} title="New clinic" subtitle="Creates the clinic and its owner login">
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5" noValidate>
          <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-ink-2">
            The owner signs in with their own email. A temporary password is shown once after you save; they must choose their own at first
            sign-in.
          </p>

          <div>
            <FieldLabel htmlFor="new-clinic-name">Clinic name</FieldLabel>
            <input
              id="new-clinic-name"
              {...nameField}
              onChange={(e) => {
                nameField.onChange(e);
                if (!getFieldState('code').isDirty) setValue('code', suggestCode(e.target.value));
              }}
              autoComplete="off"
              placeholder="e.g. Sahaj Physio, Sector 62"
              aria-invalid={!!errors.name}
              className={cn(inputClass, errors.name && 'border-danger')}
            />
            {errors.name && <p className="mt-1.5 text-xs font-medium text-danger">{errors.name.message}</p>}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <FieldLabel htmlFor="new-clinic-code">Clinic code</FieldLabel>
              <input
                id="new-clinic-code"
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
                aria-describedby="new-clinic-code-help"
                className={cn(inputClass, 'font-mono uppercase', errors.code && 'border-danger')}
              />
              {errors.code && <p className="mt-1.5 text-xs font-medium text-danger">{errors.code.message}</p>}
              <p id="new-clinic-code-help" className="mt-1.5 text-xs text-muted">
                Starts every Patient ID. 2 to 6 letters or digits, never used by another clinic. Clinics cannot change it.
              </p>
            </div>
            <div>
              <FieldLabel htmlFor="new-clinic-type">Client type</FieldLabel>
              <select id="new-clinic-type" {...register('type')} className={inputClass}>
                {CLIENT_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {CLIENT_TYPE_LABEL[t]}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <fieldset>
            <legend className="mb-1.5 text-xs font-semibold text-ink-2">Tools to switch on</legend>
            {catalog.isLoading ? (
              <p className="text-xs text-muted">Loading tools...</p>
            ) : catalog.isError ? (
              <p role="alert" className="text-xs font-medium text-danger">
                Could not load the tool list. Close this panel and open it again.
              </p>
            ) : (
              <ul className="grid gap-2 sm:grid-cols-2">
                {catalog.products.map((p) => (
                  <li key={p.key}>
                    <label className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-[10px] border border-line bg-card px-3 py-2 text-sm text-ink">
                      <input
                        type="checkbox"
                        checked={tools.includes(p.key)}
                        onChange={() => toggleTool(p.key)}
                        className="h-4 w-4 accent-[var(--color-grove)]"
                      />
                      <span className="min-w-0">{p.name}</span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
          </fieldset>

          <div className="space-y-4 border-t border-line pt-5">
            <h3 className="font-display text-sm font-bold text-ink">Clinic owner</h3>
            <div className="grid gap-4 sm:grid-cols-[7rem_minmax(0,1fr)_minmax(0,1fr)]">
              <div>
                <FieldLabel htmlFor="owner-prefix">Title</FieldLabel>
                <select id="owner-prefix" {...register('name_prefix')} className={inputClass}>
                  <option value="">None</option>
                  {NAME_PREFIXES.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <FieldLabel htmlFor="owner-first">First name</FieldLabel>
                <input
                  id="owner-first"
                  {...register('first_name')}
                  autoComplete="off"
                  aria-invalid={!!errors.first_name}
                  className={cn(inputClass, errors.first_name && 'border-danger')}
                />
                {errors.first_name && <p className="mt-1.5 text-xs font-medium text-danger">{errors.first_name.message}</p>}
              </div>
              <div>
                <FieldLabel htmlFor="owner-last">Last name</FieldLabel>
                <input
                  id="owner-last"
                  {...register('last_name')}
                  autoComplete="off"
                  aria-invalid={!!errors.last_name}
                  className={cn(inputClass, errors.last_name && 'border-danger')}
                />
                {errors.last_name && <p className="mt-1.5 text-xs font-medium text-danger">{errors.last_name.message}</p>}
              </div>
            </div>
            <div>
              <FieldLabel htmlFor="owner-email">Email (login ID)</FieldLabel>
              <input
                id="owner-email"
                type="email"
                inputMode="email"
                autoCapitalize="none"
                autoComplete="off"
                {...register('email')}
                placeholder="owner@theirclinic.com"
                aria-invalid={!!errors.email}
                className={cn(inputClass, errors.email && 'border-danger')}
              />
              {errors.email && <p className="mt-1.5 text-xs font-medium text-danger">{errors.email.message}</p>}
              <p className="mt-1.5 text-xs text-muted">The owner&apos;s own real email. Never a shared address.</p>
            </div>
            <div>
              <FieldLabel htmlFor="owner-phone">Phone (optional)</FieldLabel>
              <Controller
                control={control}
                name="phone"
                render={({ field }) => (
                  <PhoneInput id="owner-phone" value={field.value} onChange={field.onChange} onBlur={field.onBlur} errorMessage={errors.phone?.message} />
                )}
              />
            </div>
          </div>

          <div>
            <FieldLabel htmlFor="new-clinic-org">Organization (optional)</FieldLabel>
            <select id="new-clinic-org" {...register('organization_id')} className={inputClass} disabled={orgs.isLoading}>
              <option value="">New customer, no organization yet</option>
              {(orgs.data?.data ?? []).map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
            <p className="mt-1.5 text-xs text-muted">Pick one only when this clinic is a branch of an existing customer.</p>
          </div>

          <div>
            <FieldLabel htmlFor="new-clinic-reason">Reason (required)</FieldLabel>
            <textarea
              id="new-clinic-reason"
              rows={3}
              maxLength={REASON_MAX}
              placeholder="e.g. New customer as per signed order form"
              aria-invalid={!!errors.reason}
              {...register('reason')}
              className={cn(textareaClass, errors.reason && 'border-danger')}
            />
            {errors.reason && <p className="mt-1.5 text-xs font-medium text-danger">{errors.reason.message}</p>}
          </div>

          {serverError ? (
            <p role="alert" className="rounded-[10px] border border-danger/20 bg-danger-wash px-3 py-2.5 text-xs font-medium text-danger">
              {serverError}
              {create.isError && isPlatformApiError(create.error) && create.error.status === 0 ? (
                <span className="mt-1 block font-normal">
                  If the connection dropped, check the Organizations list before saving again: the clinic may already exist. If it does, use
                  Reset owner password on its page.
                </span>
              ) : null}
            </p>
          ) : null}

          <div className="flex flex-col-reverse gap-2.5 border-t border-line pt-5 sm:flex-row sm:justify-end">
            <Button type="button" variant="secondary" onClick={onClose} disabled={create.isPending} className="h-11 sm:h-10">
              Cancel
            </Button>
            <Button type="submit" disabled={create.isPending} className="h-11 sm:h-10">
              {create.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Create clinic
            </Button>
          </div>
        </form>
      </SlideOver>

      {issued ? (
        <TempPasswordModal
          title={`${issued.clinicName} is ready`}
          who={issued.ownerName ? `Owner: ${issued.ownerName} · Login: ${issued.email}` : `Owner login: ${issued.email}`}
          password={issued.password}
          onClose={() => {
            setIssued(null);
            toast.success(`Clinic "${issued.clinicName}" created`);
          }}
        />
      ) : null}
    </>
  );
}
