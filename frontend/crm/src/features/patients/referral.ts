/* The referral sources offered in the dropdown. These are the stored values. */
export const REFERRAL_OPTIONS = [
  'Google search',
  'AI search (ChatGPT, Gemini etc.)',
  'Walk-in',
  'Friend or family',
  'Doctor referral',
  'Previous treatment',
  'Practo / Justdial / other app',
  'Social media',
] as const;

export type ReferralOption = (typeof REFERRAL_OPTIONS)[number];
