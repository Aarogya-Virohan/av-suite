/**
 * bcrypt on the backend only accepts passwords up to 72 bytes (UTF-8). The
 * API answers 422 above that; checking here gives the message before submit.
 */
export const MAX_PASSWORD_BYTES = 72;

export function passwordTooLong(password: string): boolean {
  return new TextEncoder().encode(password).length > MAX_PASSWORD_BYTES;
}

export const PASSWORD_TOO_LONG_MESSAGE = 'Password is too long (max 72 English characters, fewer with other scripts or emoji)';

/** D-045: shortest password a user may choose for themselves. */
export const PASSWORD_MIN_LENGTH = 10;

export interface PasswordHint {
  id: 'length' | 'email' | 'current' | 'bytes';
  text: string;
  ok: boolean;
}

/**
 * Live hints for the change-password form (D-045). The backend checks the
 * same rules and has the last word; this only tells the person early.
 * `email` and `current` are compared case-insensitively / exactly as typed.
 */
export function passwordHints(newPassword: string, ctx: { email?: string | null; current?: string }): PasswordHint[] {
  const email = (ctx.email ?? '').trim().toLowerCase();
  const hints: PasswordHint[] = [
    { id: 'length', text: `At least ${PASSWORD_MIN_LENGTH} characters`, ok: newPassword.length >= PASSWORD_MIN_LENGTH },
    { id: 'email', text: 'Not the same as your email', ok: !email || newPassword.trim().toLowerCase() !== email },
    {
      id: 'current',
      text: 'Different from the temporary or current password',
      ok: !ctx.current || newPassword !== ctx.current,
    },
  ];
  if (passwordTooLong(newPassword)) hints.push({ id: 'bytes', text: PASSWORD_TOO_LONG_MESSAGE, ok: false });
  return hints;
}

export function passwordAcceptable(newPassword: string, ctx: { email?: string | null; current?: string }): boolean {
  return newPassword.length > 0 && passwordHints(newPassword, ctx).every((h) => h.ok);
}
