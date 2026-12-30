/**
 * A discount above this percent of the subtotal needs a written reason.
 * Mirrors DISCOUNT_REASON_THRESHOLD in backend/app/services/billing.py;
 * the server rejects the invoice (422) when the reason is missing.
 */
export const DISCOUNT_REASON_THRESHOLD = 20;

export interface DiscountInput {
  mode: 'amount' | 'percent';
  /** Percent as typed (percent mode). */
  percent: number;
  /** Discount in rupees (amount mode). */
  amount: number;
  /** Invoice subtotal in rupees. */
  subtotal: number;
}

const toPaise = (rupees: number) => Math.round(rupees * 100);

/**
 * Same test as the server, in whole paise / hundredths so that exactly 20%
 * never trips on float error:
 * - percent mode: the percent sent (rounded to 2 places) is above 20;
 * - amount mode: the discount is above 20% of the subtotal.
 */
export function needsDiscountReason({ mode, percent, amount, subtotal }: DiscountInput): boolean {
  if (mode === 'percent') {
    return Math.round(percent * 100) > DISCOUNT_REASON_THRESHOLD * 100;
  }
  return toPaise(amount) * 100 > toPaise(subtotal) * DISCOUNT_REASON_THRESHOLD;
}

/** The server's words for the same refusal (DISCOUNT_NEEDS_PERMISSION). */
export const DISCOUNT_NEEDS_PERMISSION = `A discount above ${DISCOUNT_REASON_THRESHOLD}% needs an extra permission. Ask your admin.`;

/** What is wrong with the discount as it is typed, or null. An empty field is not an error yet. */
export function discountProblem({ mode, percent, amount, subtotal }: { mode: 'amount' | 'percent'; percent: string; amount: number; subtotal: number }): string | null {
  if (mode === 'percent') {
    const n = Number(percent);
    return percent.trim() !== '' && !(n >= 0 && n <= 100) ? 'The discount must be between 0% and 100%' : null;
  }
  if (amount < 0) return 'The discount cannot be below 0';
  // Without a price yet there is nothing to compare with.
  return subtotal > 0 && toPaise(amount) > toPaise(subtotal) ? 'Discount cannot be more than the subtotal' : null;
}
