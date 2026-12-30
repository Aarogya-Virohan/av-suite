import type { Resolver } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { patientFormSchema, type PatientFormValues } from '../../lib/schemas';

const checkAll = zodResolver(patientFormSchema);

/**
 * Add Patient and Edit Patient: everything patientFormSchema asks for, except
 * that the last name may be empty (many people have one name only; the server
 * takes it). The public patient form uses the schema itself and still asks.
 */
export const staffPatientResolver: Resolver<PatientFormValues> = async (values, context, options) => {
  const result = await checkAll(values, context, options);
  if (!('last_name' in result.errors) || values.last_name.trim()) return result;
  const errors = { ...result.errors };
  delete errors.last_name;
  return Object.keys(errors).length ? { values: {}, errors } : { values, errors: {} };
};
