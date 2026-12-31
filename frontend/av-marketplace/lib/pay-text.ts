// The words shown for an answer that is not a success. Decided by code, never by message.
import type { ApiAnswer } from './pay-api';

export const NOT_OPEN = 'Online payment is not open yet.';
export const NOT_REACHED = 'We could not reach our service. Please check your connection and try again.';
export const TRY_LATER = 'This did not work right now. Please try again in a few minutes.';
export const ADMIN_ONLY = 'Only the clinic admin can buy.';
export const SIGN_IN_AGAIN = 'Please sign in again.';
export const PAUSED = 'This clinic account is paused. Please contact AV support.';
export const CRM_STEP = 'There is one step to finish in the CRM first. Then sign in here again.';

function waitText(seconds: unknown): string {
  const minutes = typeof seconds === 'number' && seconds > 0 ? Math.ceil(seconds / 60) : 0;
  return minutes ? `Too many tries. Please wait ${minutes} minute${minutes === 1 ? '' : 's'} and try again.` : 'Too many tries. Please wait a few minutes and try again.';
}

/** Codes whose own words fit this page better than those of the API. */
const OWN: Record<string, string> = {
  PAYMENTS_NOT_AVAILABLE: NOT_OPEN,
  EMAIL_TAKEN: 'This email already has an AV Suite account. Please sign in to buy.',
  WORKSPACE_SUSPENDED: PAUSED,
  PASSWORD_CHANGE_REQUIRED: CRM_STEP,
  TWO_STEP_SETUP_REQUIRED: CRM_STEP,
  CART_EMPTY: 'Please add at least one tool to your cart.',
  GST_RATES_DIFFER: 'These tools cannot be paid for together. Please buy them one at a time.',
};

/** What the API says about these is written for the buyer. */
const FROM_API = [
  'CART_DUPLICATE_TOOL', 'TOOL_NOT_FOR_SALE', 'TOOL_PRICE_MISSING', 'CART_ABOVE_LIMIT', 'CART_NOT_AVAILABLE', 'CHECKOUT_CHOICE_INVALID', 'PRICE_CHANGED',
  'PAYMENT_RECEIVED', 'PAYMENT_PROVIDER_UNAVAILABLE', 'STATE_INVALID', 'GSTIN_INVALID', 'SIGN_UP_NOT_AVAILABLE', 'ALREADY_ACTIVE', 'TOOLS_MISSING',
  'CHECKOUT_IN_PROGRESS', 'BILLING_STATE_REQUIRED', 'PAYMENT_NOT_CONFIRMED', 'NOT_FOUND', 'PAYMENT_UPDATE_NOT_NEEDED', 'CHECKOUT_NOT_READY',
  'LOGIN_ALREADY_SET', 'LOGIN_MAIL_LIMIT', 'LOGIN_MAIL_NOT_AVAILABLE',
];

export function problemText({ status, code, message, details }: ApiAnswer): string {
  if (status === 0) return NOT_REACHED;
  if (status === 429) return waitText(details.retry_after);
  if (code && OWN[code]) return OWN[code];
  if (code && FROM_API.includes(code) && message) return message;
  if (status === 401) return SIGN_IN_AGAIN;
  if (status === 403) return ADMIN_ONLY;
  return status === 422 ? 'Please check your details and try again.' : TRY_LATER;
}
