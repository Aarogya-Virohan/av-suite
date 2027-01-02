'use client';

import React, { useState } from 'react';
import { useForm, useWatch, type Resolver } from 'react-hook-form';
import { toast } from 'sonner';
import { Loader2 } from 'lucide-react';
import { SlideOver } from '../../../components/ui/SlideOver';
import { PatientFormValues, toPatientPayload } from '../../../lib/schemas';
import { formatPersonName } from '../../../lib/person-name';
import { useReloadPatient, useUpdatePatient } from '../api';
import { apiErrorCode } from '../../../lib/api-client';
import { normalizePhone } from '../../../lib/phone';
import { Patient } from '../../../types/api';
import { Button } from '../../../components/ui/brand';
import { staffPatientResolver } from '../staffPatientForm';
import { PatientFormFields } from './PatientFormFields';
import { PreferredLanguageField } from './PreferredLanguageField';
import { SamePhoneHint, useSamePhone } from './SamePhoneHint';

interface EditPatientSlideOverProps {
  isOpen: boolean;
  onClose: () => void;
  patient: Patient;
}

/*
 * The old form filled a missing gender with 'male' and a missing referral with
 * 'Direct Walk-in', so saving any edit wrote those invented values into the
 * record. Blanks now stay blank (null), and DOB can be cleared.
 */
const fromPatient = (patient: Patient): PatientFormValues => ({
  first_name: patient.first_name,
  last_name: patient.last_name,
  date_of_birth: patient.date_of_birth || '',
  age: patient.age != null ? String(patient.age) : '',
  phone: patient.phone || '',
  gender: (patient.gender as PatientFormValues['gender']) ?? null,
  chief_complaint: patient.chief_complaint || '',
  referral_source: patient.referral_source ?? null,
  preferred_language: patient.preferred_language ?? null,
  status: patient.status,
});

type Payload = ReturnType<typeof toPatientPayload>;

/** Only what the person changed, so a save never puts old values back. */
function changedFields(before: PatientFormValues, after: PatientFormValues): Partial<PatientFormValues> {
  const old: Payload = toPatientPayload(before);
  const now: Payload = toPatientPayload(after);
  const keys = (Object.keys(now) as (keyof Payload)[]).filter((key) => now[key] !== old[key]);
  // The server compares the two with each other, so they always go together.
  if (keys.includes('age') || keys.includes('date_of_birth')) keys.push('age', 'date_of_birth');
  return Object.fromEntries(keys.map((key) => [key, now[key]])) as Partial<PatientFormValues>;
}

/*
 * Rules for new input do not lock an old record: a patient saved without a
 * complaint (for example from a lead), or with a name in other
 * letters, can still get a new phone number. Whatever is changed is checked.
 */
const MAY_STAY_AS_IT_IS = ['first_name', 'last_name', 'chief_complaint'] as const;
const checkChanged =
  (before: PatientFormValues): Resolver<PatientFormValues> =>
  async (values, context, options) => {
    const result = await staffPatientResolver(values, context, options);
    const errors = { ...result.errors };
    for (const key of MAY_STAY_AS_IT_IS) if (values[key].trim() === before[key].trim()) delete errors[key];
    return Object.keys(errors).length ? { values: {}, errors } : { values, errors: {} };
  };

export function EditPatientSlideOver({ isOpen, onClose, patient }: EditPatientSlideOverProps) {
  const updatePatient = useUpdatePatient();
  const reloadPatient = useReloadPatient();
  /** What the form was filled with: the changes are measured against it, not against a later reload. */
  const [start, setStart] = useState(() => ({ values: fromPatient(patient), updatedAt: patient.updated_at }));
  const [changedElsewhere, setChangedElsewhere] = useState(false);
  const [reloading, setReloading] = useState(false);
  /** Counts the fillings: the fields start anew with each, also those that keep a choice of their own. */
  const [filling, setFilling] = useState(0);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
    control,
    setValue,
} = useForm<PatientFormValues>({
    resolver: checkChanged(start.values),
    defaultValues: fromPatient(patient),
  });
  const phone = useWatch({ control, name: 'phone' });
  const samePhone = useSamePhone(phone, {
    enabled: isOpen && normalizePhone(phone) !== normalizePhone(start.values.phone),
    skipId: patient.id,
  });

  const fill = React.useCallback(
    (from: Patient) => {
      const values = fromPatient(from);
      setStart({ values, updatedAt: from.updated_at });
      setChangedElsewhere(false);
      reset(values);
      setFilling((n) => n + 1);
    },
    [reset],
  );
  // Filled when it opens. A reload of the page behind it must not wipe what was typed.
  const latest = React.useRef(patient);
  latest.current = patient;
  React.useEffect(() => {
    if (isOpen) fill(latest.current);
  }, [isOpen, patient.id, fill]);

  const reload = async () => {
    setReloading(true);
    try {
      const fresh = await reloadPatient(patient.id);
      if (fresh) fill(fresh);
    } catch {
      toast.error('Could not load the patient. Try again.');
    } finally {
      setReloading(false);
    }
  };

  const onSubmit = async (values: PatientFormValues) => {
    // Found only now: show it first. The button then says "Save anyway".
    if (await samePhone.isNews()) return;
    try {
      const changes = changedFields(start.values, values);
      const saved = await updatePatient.mutateAsync({
        id: patient.id,
        values: changes,
        expectedUpdatedAt: Object.keys(changes).length ? start.updatedAt : undefined,
      });
      setStart({ values, updatedAt: saved?.updated_at ?? start.updatedAt });
      setChangedElsewhere(false);
      toast.success(`Patient ${formatPersonName(null, values.first_name, values.last_name)} updated successfully`);
      onClose();
    } catch (err: any) {
      if (apiErrorCode(err) === 'CHANGED_ELSEWHERE') {
        setChangedElsewhere(true);
        return;
      }
      console.error(err);
      toast.error(err?.message || 'Failed to update patient');
    }
  };

  return (
    <SlideOver isOpen={isOpen} onClose={onClose} title="Edit Patient" subtitle="Update existing patient record">
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-6" noValidate>
        <PatientFormFields
          key={filling}
          register={register}
          control={control}
          setValue={setValue}
          errors={errors}
          idPrefix="edit-patient"
          genderRowExtra={<PreferredLanguageField control={control} idPrefix="edit-patient" />}
        />
        <SamePhoneHint found={samePhone.found} />
        {changedElsewhere && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-canvas p-3 text-sm text-ink">
            <p className="min-w-0 flex-1 basis-48">
              Someone else changed this in the meantime. Reload to see the new version. What you typed here is not saved.
            </p>
            <Button type="button" variant="secondary" onClick={reload} disabled={reloading} className="min-h-10">
              {reloading && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>Reload</span>
            </Button>
          </div>
        )}
        <div className="flex items-center justify-end gap-3 border-t border-line pt-4">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={updatePatient.isPending || isSubmitting}>
            {(updatePatient.isPending || isSubmitting) && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{samePhone.found.length ? 'Save anyway' : 'Save Changes'}</span>
          </Button>
        </div>
      </form>
    </SlideOver>
  );
}
