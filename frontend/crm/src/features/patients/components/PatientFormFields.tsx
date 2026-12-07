'use client';

import React from 'react';
import { Controller, type Control, type FieldErrors, type UseFormRegister } from 'react-hook-form';
import { ReferralSourceField } from './ReferralSourceField';
import { PhoneInput } from '../../../components/ui/PhoneInput';
import { AGE_OR_DOB_MISSING, MAX_PATIENT_AGE, type PatientFormValues } from '../../../lib/schemas';
import { FieldLabel, inputClass } from '../../../components/ui/brand';
import { clinicToday } from '../../../lib/datetime';
import { cn } from '../../../lib/cn';

const errorText = 'mt-1.5 text-xs font-medium text-danger';
const sectionTitle = 'border-b border-line pb-1.5 text-xs font-bold uppercase tracking-wider text-grove';

/** Fields shared by Add Patient and Edit Patient so both behave the same. */
export function PatientFormFields({
  register,
  control,
  errors,
  idPrefix,
}: {
  register: UseFormRegister<PatientFormValues>;
  control: Control<PatientFormValues>;
  errors: FieldErrors<PatientFormValues>;
  idPrefix: string;
}) {
  const id = (name: string) => `${idPrefix}-${name}`;
  const ageDobMissing = errors.age?.message === AGE_OR_DOB_MISSING;
  return (
    <>
      <div className="space-y-4">
        <h3 className={sectionTitle}>Demographics</h3>
        <div className="grid grid-cols-2 gap-4">
          <div>
            <FieldLabel htmlFor={id('first')}>First Name *</FieldLabel>
            <input id={id('first')} {...register('first_name')} type="text" placeholder="Rajesh" className={cn(inputClass, errors.first_name && 'border-danger')} />
            {errors.first_name && <p className={errorText}>{errors.first_name.message}</p>}
          </div>
          <div>
            <FieldLabel htmlFor={id('last')}>Last Name *</FieldLabel>
            <input id={id('last')} {...register('last_name')} type="text" placeholder="Kumar" className={cn(inputClass, errors.last_name && 'border-danger')} />
            {errors.last_name && <p className={errorText}>{errors.last_name.message}</p>}
          </div>
        </div>

        <div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <FieldLabel htmlFor={id('age')}>Age (years)</FieldLabel>
              <input
                id={id('age')}
                {...register('age')}
                type="number"
                inputMode="numeric"
                min={0}
                max={MAX_PATIENT_AGE}
                step={1}
                placeholder="e.g. 42"
                aria-invalid={!!errors.age}
                aria-describedby={id('age-hint')}
                className={cn(inputClass, errors.age && 'border-danger')}
              />
              {errors.age && !ageDobMissing && <p role="alert" className={errorText}>{errors.age.message}</p>}
            </div>
            <div>
              <FieldLabel htmlFor={id('dob')}>Date of Birth</FieldLabel>
              <input
                id={id('dob')}
                {...register('date_of_birth')}
                type="date"
                max={clinicToday()}
                aria-invalid={ageDobMissing || !!errors.date_of_birth}
                aria-describedby={id('age-hint')}
                className={cn(inputClass, (ageDobMissing || errors.date_of_birth) && 'border-danger')}
              />
              {errors.date_of_birth && !ageDobMissing && <p role="alert" className={errorText}>{errors.date_of_birth.message}</p>}
            </div>
          </div>
          {ageDobMissing ? (
            <p id={id('age-hint')} role="alert" className={errorText}>{AGE_OR_DOB_MISSING}</p>
          ) : (
            <p id={id('age-hint')} className="mt-1.5 text-xs text-slate-500">
              Enter the age or the date of birth. At least one is required.
            </p>
          )}
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <FieldLabel htmlFor={id('gender')}>Gender</FieldLabel>
            <select id={id('gender')} {...register('gender')} className={inputClass}>
              <option value="">Not specified</option>
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </select>
          </div>
        </div>

        <div>
          <FieldLabel htmlFor={id('complaint')}>Chief Complaint *</FieldLabel>
          <textarea
            id={id('complaint')}
            {...register('chief_complaint')}
            rows={3}
            placeholder="e.g. Lower back pain during prolonged sitting"
            className={cn(inputClass, 'h-auto py-2', errors.chief_complaint && 'border-danger')}
          />
          {errors.chief_complaint && <p className={errorText}>{errors.chief_complaint.message}</p>}
        </div>
      </div>

      <div className="space-y-4">
        <h3 className={sectionTitle}>Contact & Source</h3>
        <div>
          <FieldLabel htmlFor={id('phone')}>Phone Number *</FieldLabel>
          <Controller
            control={control}
            name="phone"
            render={({ field }) => (
              <PhoneInput id={id('phone')} value={field.value} onChange={field.onChange} onBlur={field.onBlur} errorMessage={errors.phone?.message} />
            )}
          />
        </div>
        <div>
          <ReferralSourceField control={control} idPrefix={idPrefix} />
        </div>
      </div>
    </>
  );
}
