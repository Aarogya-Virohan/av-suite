// The steps of signing in with an AV Suite account. The browser calls the API
// directly (its limit counts tries per address, and all visitors would share
// the address of the Next server). The token then goes to our own route, which
// keeps it in an httpOnly cookie. It is never stored or put in an address here.
import { errorCode, isRecord, text } from './values';

export interface ClinicOption { clinicId: string; name: string }

export type SignInStep =
  | { kind: 'token'; token: string }
  | { kind: 'code'; challenge: string }
  | { kind: 'clinics'; clinics: ClinicOption[]; challenge: string | null }
  /** Has to be finished in the CRM first. */
  | { kind: 'crm'; reason: 'password' | 'two-step' }
  | { kind: 'again' }
  | { kind: 'message'; text: string };

export const UNAVAILABLE = 'Sign-in is not available right now. Please try again in a few minutes.';
const say = (words: string): SignInStep => ({ kind: 'message', text: words });

/** What an answer of /auth/login or /auth/login/code asks for next. */
export function readStep(status: number, payload: unknown): SignInStep {
  const data = isRecord(payload) && isRecord(payload.data) ? payload.data : null;
  if (status === 200) {
    if (data?.must_change_password === true) return { kind: 'crm', reason: 'password' };
    if (data?.two_step_setup_required === true) return { kind: 'crm', reason: 'two-step' };
    const token = text(data?.access_token);
    return token ? { kind: 'token', token } : say(UNAVAILABLE);
  }

  const detail = isRecord(payload) && isRecord(payload.detail) ? payload.detail : {};
  const challenge = text(detail.challenge_token);
  switch (errorCode(payload)) {
    case 'TWO_STEP_CODE_REQUIRED': return challenge ? { kind: 'code', challenge } : say(UNAVAILABLE);
    case 'WORKSPACE_SELECTION_REQUIRED': {
      const clinics = (Array.isArray(detail.workspaces) ? detail.workspaces : []).flatMap((row) => {
        const clinicId = isRecord(row) ? text(row.clinic_id) : null;
        const name = isRecord(row) ? text(row.name) : null;
        return clinicId && name ? [{ clinicId, name }] : [];
      });
      return clinics.length ? { kind: 'clinics', clinics, challenge } : say(UNAVAILABLE);
    }
    case 'TWO_STEP_CODE_INCORRECT': return say('That code did not work. Please check it and try again.');
    case 'TWO_STEP_UNAVAILABLE': return say('Two-step sign-in is not available right now. Please contact AV support.');
    case 'TEMP_PASSWORD_EXPIRED': return say('This temporary password has expired. Use "Forgot password?" on the CRM sign-in page, or contact AV support.');
    case 'WORKSPACE_SUSPENDED': return say('This clinic account is paused. Please contact AV support.');
    case 'PASSWORD_CHANGE_REQUIRED': return { kind: 'crm', reason: 'password' };
    case 'TWO_STEP_SETUP_REQUIRED': return { kind: 'crm', reason: 'two-step' };
    case 'SIGN_IN_AGAIN': return { kind: 'again' };
  }
  if (status === 401) return say('The email or password is not correct.');
  if (status === 429) return say('Too many tries. Please wait a few minutes and try again.');
  if (status === 422) return say('Please check your details and try again.');
  return say(UNAVAILABLE);
}

export interface SignInApi {
  password: (email: string, password: string, clinicId?: string) => Promise<SignInStep>;
  code: (challenge: string, code: string, recovery: boolean) => Promise<SignInStep>;
  clinic: (challenge: string, clinicId: string) => Promise<SignInStep>;
  /** Hands the token to our own route. null = signed in. */
  open: (token: string) => Promise<SignInStep | null>;
}

export function signInApi(apiUrl: string | undefined, send: typeof fetch = fetch): SignInApi {
  async function post(url: string, body: object, credentials: RequestCredentials) {
    const response = await send(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      credentials,
      cache: 'no-store',
      body: JSON.stringify(body),
    });
    return { status: response.status, payload: await response.json().catch(() => null) as unknown };
  }
  async function step(path: string, body: object): Promise<SignInStep> {
    if (!apiUrl) return say(UNAVAILABLE);
    try {
      const { status, payload } = await post(`${apiUrl.replace(/\/+$/, '')}/api/v1/auth/${path}`, body, 'omit');
      return readStep(status, payload);
    } catch {
      return say(UNAVAILABLE);
    }
  }
  return {
    password: (email, password, clinicId) => step('login', { email: email.trim(), password, ...(clinicId ? { clinic_id: clinicId } : {}) }),
    code: (challenge, code, recovery) => step('login/code', { challenge_token: challenge, ...(recovery ? { recovery_code: code.trim() } : { code }) }),
    clinic: (challenge, clinicId) => step('login/code', { challenge_token: challenge, clinic_id: clinicId }),
    async open(token) {
      try {
        const { status, payload } = await post('/api/session/login', { token }, 'same-origin');
        if (status === 200) return null;
        // Our own route answers 401 when the API does not accept the token.
        return status === 401 ? { kind: 'again' } : readStep(status, payload);
      } catch {
        return say(UNAVAILABLE);
      }
    },
  };
}
