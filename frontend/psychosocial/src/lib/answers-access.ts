/** What staff read when they cannot see a patient's screening answers. */
export const ANSWERS_TITLE = 'Screening answers are not turned on for you';

const ASK_ADMIN = 'Ask your admin to turn on See screening answers.';
// Front desk can never have the option, so no one is asked to turn it on for them.
const TREATING_PROVIDERS = 'Screening answers are shown to treating providers.';

export function answersMessage(role: string | null | undefined): string {
  return role === 'front_desk' ? TREATING_PROVIDERS : ASK_ADMIN;
}
