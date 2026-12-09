import type { Assignment, SentLink } from './types';

/**
 * One rule for "Send new link", used by the patient page and the Links list.
 * An Assignment is open when status is 'active'. A SentLink says 'pending' or
 * 'expired' for the same open assignment (it only differs by the clock).
 * Completed and cancelled links get no button.
 */
export function canSendNewLink(link: Pick<Assignment, 'status'> | Pick<SentLink, 'status'>): boolean {
  const s: string = link.status;
  return s === 'active' || s === 'pending' || s === 'expired';
}
