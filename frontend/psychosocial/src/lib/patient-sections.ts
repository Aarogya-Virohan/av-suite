/**
 * What the patient page shows, in order, for a set of capabilities.
 * The page renders exactly this list, so order and gates live in one place.
 */
export type PatientSection =
  | 'header'
  | 'action'
  | 'noResults'
  | 'latest'
  | 'trend'
  | 'history'
  | 'schedules'
  | 'shared'
  | 'referrals'
  | 'delete';

export function patientSections(
  capabilities: readonly string[],
  ctx: { openRequest: boolean; consentWithdrawn: boolean },
): PatientSection[] {
  const can = (c: string) => capabilities.includes(c);
  const out: PatientSection[] = ['header'];
  if (can('screening.assign') && (ctx.openRequest || ctx.consentWithdrawn)) out.push('action');
  if (can('screening.view')) out.push('latest', 'trend', 'history');
  else out.push('noResults');
  if (can('screening.assign')) out.push('schedules');
  if (can('screening.view')) out.push('shared', 'referrals');
  if (can('screening.delete')) out.push('delete');
  return out;
}
