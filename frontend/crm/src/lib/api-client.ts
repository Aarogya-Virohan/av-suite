import axios, { AxiosError, type AxiosAdapter, type InternalAxiosRequestConfig } from 'axios';
import { getStoredToken, clearStoredTokens, sessionIsOver } from './auth';
import { IDEMPOTENCY_HEADER, answerIsUnclear, joinSame, startSave, tokenPerson } from './api-client-once';
import { useAuthStore } from '../store';
import { canReauthenticate, reauthenticate } from './api-client-reauth';
import { asset, redirectToHubLogin, rememberPageOwner } from './hub';
import { SUSPENDED_CODE, reportSuspended } from './suspended';

/** D-045: the account still has a temporary password; every endpoint but change-password answers 403 with this code. */
export const PASSWORD_CHANGE_REQUIRED_CODE = 'PASSWORD_CHANGE_REQUIRED';
export const TWO_STEP_SETUP_REQUIRED_CODE = 'TWO_STEP_SETUP_REQUIRED';

/** A wrong current password must not end the session, so change-password is exempt from the 401 sign-out. */
// A 401 on these is a wrong password or an old sign-in step, not an ended session.
const NO_SIGNOUT_PATHS = ['/auth/change-password', '/auth/login', '/auth/login/code'];

/** Pages for a signed-out person: an old session found there is cleared, but nobody is sent away from the page. */
const SIGNED_OUT_PAGES = ['/login', '/forgot-password', '/reset-password'];

const rawBaseUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const BASE_URL = rawBaseUrl.replace(/\/+$/, '');
export const FORBIDDEN_MESSAGE = "You don't have access to this. Ask your admin.";

export const GENERIC_ERROR_MESSAGE = 'Something went wrong. Please try again.';
export const NETWORK_MESSAGE = 'Could not reach AV Suite. Please check your internet connection and try again.';

export const API_BASE_URL = `${BASE_URL}/api/v1`;

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

/** Backend error code (e.g. PRODUCT_NOT_ENTITLED) from the app error envelope. */
export type ApiError = AxiosError & { apiErrorCode?: string };

/** Returns the backend error code of a failed request, if it sent one. */
export function apiErrorCode(error: unknown): string | undefined {
  return (error as ApiError | null)?.apiErrorCode;
}

type Config = InternalAxiosRequestConfig & { savesOnce?: boolean; signedInAgain?: boolean };

/** Lowest point of every request: joins a double click, sends the key of a new record (BT-B5, BT-B6). */
function onceAdapter(send: AxiosAdapter): AxiosAdapter {
  return (config) => {
    const method = config.method ?? 'get';
    const path = axios.getUri({ url: config.url, params: config.params });
    // Forms with files are not text; they are never joined.
    const body = config.data === undefined || config.data === null ? '' : typeof config.data === 'string' ? config.data : null;
    const token = String(config.headers.Authorization ?? '');
    return joinSame(method, path, body, token, async () => {
      const save = startSave(method, path, body, token);
      if (save) config.headers.set(IDEMPOTENCY_HEADER, save.key);
      try {
        return await send(config);
      } catch (err) {
        const answer = (err as AxiosError<{ detail?: { code?: string } }>).response;
        if (answerIsUnclear(answer?.status, answer?.data && readCode(answer.data))) save?.lost();
        throw err;
      }
    });
  };
}

/** The adapter sees the answer before axios has parsed it. */
function readCode(data: unknown): string | null {
  try {
    const body = (typeof data === 'string' ? JSON.parse(data) : data) as { detail?: { code?: unknown } };
    return typeof body?.detail?.code === 'string' ? body.detail.code : null;
  } catch {
    return null;
  }
}

// Interceptor to attach access token
apiClient.interceptors.request.use((config: Config) => {
  const token = getStoredToken();
  if (token && config.headers) {
    config.headers.Authorization = `Bearer ${token}`;
    rememberPageOwner(token);
  }
  if (!config.savesOnce) {
    config.savesOnce = true;
    config.adapter = onceAdapter(axios.getAdapter(config.adapter ?? apiClient.defaults.adapter));
  }
  return config;
});

// Interceptor to extract backend's actual error message and handle 401 unauthenticated
apiClient.interceptors.response.use(
  (response) => response,
  (error: ApiError) => {
    // The backend answers in two shapes: FastAPI's {detail} (string or
    // validation array) and the app exception envelope
    // {data: null, meta: {error: {code, message}}} used for e.g.
    // PRODUCT_NOT_ENTITLED. The second one used to be ignored, so the
    // message was lost and the console showed "{}".
    const responseData = error.response?.data as
      | {
          detail?: string | Array<{ msg?: string }> | { code?: string; message?: string };
          message?: string;
          meta?: { error?: { code?: string; message?: string; details?: unknown } } | null;
        }
      | undefined;

    let detailMessage: string | undefined;

    if (responseData) {
      const envelopeError = responseData.meta?.error;
      if (typeof responseData.detail === 'string') {
        detailMessage = responseData.detail;
      } else if (Array.isArray(responseData.detail)) {
        detailMessage = responseData.detail
          // Pydantic prefixes custom validator messages with "Value error, ".
          .map((item) => (typeof item === 'object' && item && item.msg ? item.msg.replace(/^Value error, /, '') : JSON.stringify(item)))
          .join(', ');
      } else if (responseData.detail && typeof responseData.detail === 'object') {
        // Structured errors such as {code: 'WORKSPACE_SELECTION_REQUIRED',
        // message, workspaces} from login. Without this the user saw only
        // "Request failed with status code 400".
        if (typeof responseData.detail.message === 'string') detailMessage = responseData.detail.message;
        if (typeof responseData.detail.code === 'string') error.apiErrorCode = responseData.detail.code;
      } else if (envelopeError && typeof envelopeError.message === 'string') {
        detailMessage = envelopeError.message;
      } else if (typeof responseData.message === 'string') {
        detailMessage = responseData.message;
      }
      if (envelopeError && typeof envelopeError.code === 'string') {
        error.apiErrorCode = envelopeError.code;
      }
    }

    if (detailMessage) {
      error.message = detailMessage;
    } else if (!error.response) {
      // UI copy rule: never "Network Error" on screen.
      error.message = NETWORK_MESSAGE;
    } else if (/^Request failed with status code \d+$/.test(error.message)) {
      // UI copy rule: never a status code on screen.
      error.message = GENERIC_ERROR_MESSAGE;
    }

    // #9: a 403 without a known code carries the raw capability key
    // ("Missing required capability: documents.upload"). Never show that.
    if (error.response?.status === 403 && !error.apiErrorCode) {
      error.message = FORBIDDEN_MESSAGE;
    }

    // U4: clinic or organization paused. Clear the session and show the
    // full-page suspended screen (SuspendedScreen in AppProviders).
    if (error.response?.status === 403 && error.apiErrorCode === SUSPENDED_CODE) {
      reportSuspended(responseData?.meta?.error?.details);
      useAuthStore.getState().logout();
    }

    // D-045: temporary password. Keep the session; the forced screen takes over.
    if (error.response?.status === 403 && error.apiErrorCode === PASSWORD_CHANGE_REQUIRED_CODE) {
      useAuthStore.getState().setMustChangePassword(true);
    }

    // AUTH-b: the clinic asks for two-step sign-in. Keep the session; the setup screen takes over.
    if (error.response?.status === 403 && error.apiErrorCode === TWO_STEP_SETUP_REQUIRED_CODE) {
      useAuthStore.getState().setTwoStepSetupRequired(true);
    }

    // On 401 Unauthorized: clear tokens, reset auth state, and redirect to login
    if (error.response?.status === 401 && !NO_SIGNOUT_PATHS.some((p) => (error.config?.url ?? '').endsWith(p))) {
      // Already signed out, the page is leaving. A late answer must not replace that
      // address with one that brings the next person back to this page (LIVE-D26).
      if (sessionIsOver() && !getStoredToken()) return Promise.reject(error);
      // BT-B8: a page is open and may hold typed text. Ask for the password there,
      // then send the same request again.
      const config = error.config as Config | undefined;
      if (canReauthenticate() && config && !config.signedInAgain) {
        const sent = String(config.headers.Authorization ?? '');
        const now = getStoredToken();
        if (now && sent !== `Bearer ${now}` && tokenPerson(now) !== '' && tokenPerson(now) === tokenPerson(sent)) {
          // The same person signed in again meanwhile (another tab, or the dialog just now).
          return apiClient.request({ ...config, signedInAgain: true } as Config);
        }
        return reauthenticate().then((ok) => {
          if (!ok) return Promise.reject(error);
          return apiClient.request({ ...config, signedInAgain: true } as Config);
        });
      }
      clearStoredTokens();
      // Clear Zustand in-memory auth state — .getState() is valid outside React per Zustand docs
      useAuthStore.getState().logout();
      if (typeof window !== 'undefined' && !SIGNED_OUT_PAGES.some((p) => window.location.pathname === asset(p))) {
        if (!redirectToHubLogin({ expired: true })) window.location.href = asset('/login');
      }
    }

    // A 403 is an expected, handled outcome (the page shows a restricted or
    // "not enabled" state), so it is a warning, not an error. console.error
    // made the Next.js dev overlay report every one as an "Issue".
    if (error.response?.status === 403 && error.apiErrorCode !== SUSPENDED_CODE && error.apiErrorCode !== PASSWORD_CHANGE_REQUIRED_CODE && error.apiErrorCode !== TWO_STEP_SETUP_REQUIRED_CODE) {
      console.warn('Permission denied (403):', detailMessage || error.response.data);
    }

    return Promise.reject(error);
  }
);
