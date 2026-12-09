import React from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { AGE_DOB_MISMATCH, ageDobError, ageFromDob, currentAge, dobMatchesAge } from './ageDob';
import { patientFormSchema, type PatientFormValues } from '../../lib/schemas';
import { PatientFormFields } from './components/PatientFormFields';
import { AgeDobSlideOver } from './components/AgeDobSlideOver';

afterEach(cleanup);

// 9 Dec 2026, midday in India
const NOW = new Date('2026-12-09T06:30:00Z');

describe('age and date of birth agree', () => {
  it('the message is the one asked for', () => {
    expect(AGE_DOB_MISMATCH).toBe('Age and date of birth do not match.');
  });

  it('works out the age from the date of birth', () => {
    expect(ageFromDob('2021-01-01', NOW)).toBe(5);
    expect(ageFromDob('2006-12-09', NOW)).toBe(20); // birthday today
    expect(ageFromDob('2006-12-10', NOW)).toBe(19); // tomorrow
    expect(ageFromDob('2999-01-01', NOW)).toBeNull();
    expect(ageFromDob('', NOW)).toBeNull();
    expect(ageFromDob('not a date', NOW)).toBeNull();
  });

  it('shows one age: from the date of birth when there is one, else the stored age', () => {
    expect(currentAge(19, '2021-01-01', NOW)).toBe(5);
    expect(currentAge('34', '', NOW)).toBe(34);
    expect(currentAge(null, '1990-05-01', NOW)).toBe(36);
    expect(currentAge(null, null, NOW)).toBeNull();
  });

  it('allows one year of difference and no more', () => {
    expect(dobMatchesAge('19', '2006-12-09', NOW)).toBe(true);
    expect(dobMatchesAge('21', '2006-12-09', NOW)).toBe(true);
    expect(dobMatchesAge('22', '2006-12-09', NOW)).toBe(false);
    expect(dobMatchesAge('19', '2021-01-01', NOW)).toBe(false);
    expect(dobMatchesAge('', '2021-01-01', NOW)).toBe(true);
    expect(dobMatchesAge('19', '', NOW)).toBe(true);
  });

  it('the small forms stop a mismatch before sending', () => {
    expect(ageDobError('19', '2021-01-01', NOW)).toBe(AGE_DOB_MISMATCH);
    expect(ageDobError('19', '2006-06-01', NOW)).toBeNull();
    expect(ageDobError('19', '', NOW)).toBeNull();
    expect(ageDobError('', '2021-01-01', NOW)).toBeNull();
  });

  it('the patient form schema stops it too, and says it once, on age', () => {
    const base: PatientFormValues = {
      first_name: 'Asha', last_name: 'Verma', date_of_birth: '2021-01-01', age: '19', phone: '9876501234',
      gender: '', chief_complaint: 'Knee', referral_source: null, status: 'active',
    };
    const bad = patientFormSchema.safeParse(base);
    expect(bad.success).toBe(false);
    expect(bad.error?.issues.map((i) => [i.path[0], i.message])).toEqual([['age', AGE_DOB_MISMATCH]]);
    expect(patientFormSchema.safeParse({ ...base, age: '5' }).success).toBe(true);
    expect(patientFormSchema.safeParse({ ...base, age: '' }).success).toBe(true);
    expect(patientFormSchema.safeParse({ ...base, date_of_birth: '' }).success).toBe(true);
  });
});

function FieldsHarness() {
  const { register, control, setValue, formState: { errors } } = useForm<PatientFormValues>({
    resolver: zodResolver(patientFormSchema),
    defaultValues: { first_name: '', last_name: '', date_of_birth: '', age: '', phone: '', gender: null, chief_complaint: '', referral_source: null, status: 'active' },
  });
  return <PatientFormFields register={register} control={control} setValue={setValue} errors={errors} idPrefix="t" />;
}

describe('the date of birth fills in the age', () => {
  it('in the patient form fields (Add, Edit and the public form)', () => {
    const { container } = render(<FieldsHarness />);
    const age = container.querySelector('#t-age') as HTMLInputElement;
    const dob = container.querySelector('#t-dob') as HTMLInputElement;
    fireEvent.change(age, { target: { value: '19' } });
    fireEvent.change(dob, { target: { value: '2006-01-01' } });
    expect(age.value).toBe(String(ageFromDob('2006-01-01')));
    fireEvent.change(dob, { target: { value: '' } });
    expect(age.value).toBe(String(ageFromDob('2006-01-01'))); // clearing it leaves the age alone
  });

  it('in the small age and date of birth form', () => {
    render(<AgeDobSlideOver isOpen title="t" confirmLabel="Save" saving={false} onClose={() => {}} onConfirm={() => {}} />);
    fireEvent.change(screen.getByLabelText('Date of birth'), { target: { value: '2000-06-15' } });
    expect((screen.getByLabelText('Age (years)') as HTMLInputElement).value).toBe(String(ageFromDob('2000-06-15')));
    fireEvent.change(screen.getByLabelText('Age (years)'), { target: { value: '90' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(screen.getByRole('alert').textContent).toBe(AGE_DOB_MISMATCH);
  });
});
