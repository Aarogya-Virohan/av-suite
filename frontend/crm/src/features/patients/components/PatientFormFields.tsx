'use client';

import React from 'react';
import { Controller, type Control, type FieldErrors, type UseFormRegister, type UseFormSetValue } from 'react-hook-form';
import { ReferralSourceField } from './ReferralSourceField';
import { PhoneInput } from '../../../components/ui/PhoneInput';
import { AGE_OR_DOB_MISSING, MAX_PATIENT_AGE, type PatientFormValues } from '../../../lib/schemas';
import { FieldLabel, inputClass } from '../../../components/ui/brand';
import { clinicToday } from '../../../lib/datetime';
import { ageFieldFor } from '../ageDob';
import { cn } from '../../../lib/cn';
import { STAFF_FIELDS_COPY, type PatientFieldsCopy } from '../patientFieldsCopy';

const errorText = 'mt-1.5 text-xs font-medium text-danger';
// Two fields side by side only while both have room. In rem, so larger text puts
// them under each other instead of cutting the date or the language.
const pair = 'grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-4';
const sectionTitle = 'border-b border-line pb-1.5 text-xs font-bold uppercase tracking-wider text-grove';

/**
 * Fields shared by Add Patient, Edit Patient and the public patient form, so all
 * three ask for the same things and check them the same way. A new patient field
 * is added here (and in patientFormSchema), nowhere else.
 */
export function PatientFormFields({
  register,
  control,
  setValue,
  errors,
  idPrefix,
  copy = STAFF_FIELDS_COPY,
  genderRowExtra,
}: {
  register: UseFormRegister<PatientFormValues>;
  /** The date of birth fills in the age. */
  setValue: UseFormSetValue<PatientFormValues>;
  control: Control<PatientFormValues>;
  errors: FieldErrors<PatientFormValues>;
  idPrefix: string;
  copy?: PatientFieldsCopy;
  /** Staff screens put one more field next to Gender; the public form passes none. */
  genderRowExtra?: React.ReactNode;
}) {
  const id = (name: string) => `${idPrefix}-${name}`;
  const ageDobMissing = errors.age?.message === AGE_OR_DOB_MISSING;
  const say = (message?: string) => (message ? (copy.errors[message] ?? message) : message);
  return (
    <>
      <div className="space-y-4">
        <h3 className={sectionTitle}>{copy.aboutSection}</h3>
        <div className="grid grid-cols-1 gap-4 min-[400px]:grid-cols-2">
          <div>
            <FieldLabel htmlFor={id('first')}>{copy.firstName}</FieldLabel>
            <input id={id('first')} {...register('first_name')} type="text" placeholder={copy.firstNamePlaceholder} className={cn(inputClass, errors.first_name && 'border-danger')} />
            {errors.first_name && <p className={errorText}>{say(errors.first_name.message)}</p>}
          </div>
          <div>
            <FieldLabel htmlFor={id('last')}>{copy.lastName}</FieldLabel>
            <input id={id('last')} {...register('last_name')} type="text" placeholder={copy.lastNamePlaceholder} className={cn(inputClass, errors.last_name && 'border-danger')} />
            {errors.last_name && <p className={errorText}>{say(errors.last_name.message)}</p>}
          </div>
        </div>
        {copy.nameHint && <p className="!mt-1.5 text-xs text-slate-500">{copy.nameHint}</p>}

        <div>
          <div className={pair}>
            <div>
              <FieldLabel htmlFor={id('age')}>{copy.age}</FieldLabel>
              <input
                id={id('age')}
                {...register('age')}
                type="number"
                inputMode="numeric"
                min={0}
                max={MAX_PATIENT_AGE}
                step={1}
                placeholder={copy.agePlaceholder}
                aria-invalid={!!errors.age}
                aria-describedby={id('age-hint')}
                className={cn(inputClass, errors.age && 'border-danger')}
              />
              {errors.age && !ageDobMissing && <p role="alert" className={errorText}>{say(errors.age.message)}</p>}
            </div>
            <div>
              <FieldLabel htmlFor={id('dob')}>{copy.dob}</FieldLabel>
              <input
                id={id('dob')}
                {...register('date_of_birth', {
                  // A date of birth fills in the age; clearing it leaves the age alone.
                  onChange: (e) => {
                    const age = ageFieldFor(e.target.value);
                    if (age !== null) setValue('age', age, { shouldValidate: true });
                  },
                })}
                type="date"
                max={clinicToday()}
                aria-invalid={ageDobMissing || !!errors.date_of_birth}
                aria-describedby={id('age-hint')}
                className={cn(inputClass, (ageDobMissing || errors.date_of_birth) && 'border-danger')}
              />
              {errors.date_of_birth && !ageDobMissing && <p role="alert" className={errorText}>{say(errors.date_of_birth.message)}</p>}
            </div>
          </div>
          {ageDobMissing ? (
            <p id={id('age-hint')} role="alert" className={errorText}>{copy.ageDobMissing}</p>
          ) : (
            <p id={id('age-hint')} className="mt-1.5 text-xs text-slate-500">
              {copy.ageHint}
            </p>
          )}
        </div>

        <div className={pair}>
          <div>
            <FieldLabel htmlFor={id('gender')}>{copy.gender}</FieldLabel>
            <select id={id('gender')} {...register('gender')} className={inputClass}>
              <option value="">{copy.genderNone}</option>
              <option value="male">{copy.male}</option>
              <option value="female">{copy.female}</option>
              <option value="other">{copy.otherGender}</option>
            </select>
          </div>
          {genderRowExtra}
        </div>

        <div>
          <FieldLabel htmlFor={id('complaint')}>{copy.complaint}</FieldLabel>
          <textarea
            id={id('complaint')}
            {...register('chief_complaint')}
            rows={3}
            placeholder={copy.complaintPlaceholder}
            className={cn(inputClass, 'h-auto py-2', errors.chief_complaint && 'border-danger')}
          />
          {errors.chief_complaint && <p className={errorText}>{say(errors.chief_complaint.message)}</p>}
        </div>
      </div>

      <div className="space-y-4">
        <h3 className={sectionTitle}>{copy.contactSection}</h3>
        <div>
          <FieldLabel htmlFor={id('phone')}>{copy.phone}</FieldLabel>
          <Controller
            control={control}
            name="phone"
            render={({ field }) => (
              <PhoneInput id={id('phone')} value={field.value} onChange={field.onChange} onBlur={field.onBlur} errorMessage={say(errors.phone?.message)} copy={copy.phoneInput} />
            )}
          />
        </div>
        <div>
          <ReferralSourceField control={control} idPrefix={idPrefix} copy={copy} />
        </div>
      </div>
    </>
  );
}
