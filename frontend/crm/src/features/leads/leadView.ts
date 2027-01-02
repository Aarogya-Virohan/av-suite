import type { Lead, LeadStage } from '../../types/api';

/** Small rules and words about one lead, shared by the list, the board and the windows. */

export const isConverted = (lead: Pick<Lead, 'stage' | 'converted_patient_id'>) =>
  lead.stage === 'converted' || !!lead.converted_patient_id;

// A lost lead cannot be converted; move it back to an open stage first (founder feedback, X-1).
export const isLost = (lead: Pick<Lead, 'stage'>) => lead.stage === 'lost';

/** Still being followed up: not a patient yet and not lost. */
export const isActiveLead = (lead: Pick<Lead, 'stage' | 'converted_patient_id'>) => !isConverted(lead) && !isLost(lead);

export const STAGE_LABEL: Record<LeadStage, string> = {
  new: 'New',
  contacted: 'Contacted',
  qualified: 'Qualified',
  converted: 'Converted',
  lost: 'Lost',
};

const SOURCE_LABEL: Record<string, string> = {
  website: 'Website',
  referral: 'Referral',
  social_media: 'Social media',
  walk_in: 'Walk-in',
  advertisement: 'Advertisement',
  other: 'Other',
};

export const leadSourceLabel = (source: string | null | undefined): string =>
  source ? SOURCE_LABEL[source] ?? source.replace(/_/g, ' ') : '';

const createdDateFormat = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'Asia/Kolkata',
});

/** The India day a lead was added, like the "Created" filter counts it. */
export function formatCreated(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : createdDateFormat.format(date);
}

/** A lead has one name, a patient has two. Split at the first space, as the server does. */
export function splitLeadName(name: string): { first: string; last: string } {
  const text = name.trim();
  const at = text.search(/\s/);
  return at < 0 ? { first: text, last: '' } : { first: text.slice(0, at), last: text.slice(at).trim() };
}
