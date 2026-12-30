import { zodResolver } from '@hookform/resolvers/zod';
import type { FieldErrors, Resolver } from 'react-hook-form';
import { leadFormSchema, type LeadFormValues } from '../../lib/schemas';
import { normalizePhone } from '../../lib/phone';
import type { Lead } from '../../types/api';
import type { LeadChanges } from './api';

export const EMPTY_LEAD: LeadFormValues = { name: '', phone: '', email: '', source: '', stage: 'new', notes: '' };

/** What the form shows for a stored lead. */
export function leadFormValues(lead: Lead): LeadFormValues {
  return {
    name: lead.name,
    phone: lead.phone,
    email: lead.email ?? '',
    source: lead.source ?? '',
    stage: lead.stage,
    notes: lead.notes ?? '',
  };
}

const checked = zodResolver(leadFormSchema);

/**
 * The checks apply to what a person types. An old lead may hold a phone number
 * or an email the form would refuse today; as long as that field is left alone,
 * the rest can still be changed.
 */
export function leadResolver(stored: LeadFormValues | null): Resolver<LeadFormValues> {
  return async (values, context, options) => {
    const result = await checked(values, context, options);
    if (!stored) return result;
    const errors = Object.fromEntries(
      Object.entries(result.errors).filter(
        ([field]) => values[field as keyof LeadFormValues] !== stored[field as keyof LeadFormValues],
      ),
    ) as FieldErrors<LeadFormValues>;
    return Object.keys(errors).length ? { values: {}, errors } : { values, errors: {} };
  };
}

/** Only what the person changed, in the form the API stores. */
export function leadChanges(lead: Lead, values: LeadFormValues, lost: { reason: string; remark: string }): LeadChanges {
  const stored = leadFormValues(lead);
  const changes: LeadChanges = {};
  if (values.name !== stored.name) changes.name = values.name.trim();
  if (values.phone !== stored.phone) {
    const phone = normalizePhone(values.phone) ?? values.phone.trim();
    if (phone !== stored.phone) changes.phone = phone;
  }
  if ((values.email ?? '') !== stored.email) changes.email = (values.email ?? '').trim() || null;
  if ((values.source ?? '') !== stored.source) changes.source = values.source || null;
  if (values.stage !== stored.stage) changes.stage = values.stage;
  if (values.notes !== stored.notes) changes.notes = values.notes.trim() ? values.notes : null;
  if (values.stage === 'lost') {
    const remark = lost.remark.trim();
    if (changes.stage || lost.reason !== (lead.lost_reason ?? '') || remark !== (lead.lost_remark ?? '')) {
      changes.lost_reason = lost.reason;
      changes.lost_remark = remark || null;
    }
  }
  return changes;
}
