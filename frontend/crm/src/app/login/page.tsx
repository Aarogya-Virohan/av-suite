'use client';

import React, { useState, useEffect, useSyncExternalStore } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { toast } from 'sonner';
import { useAuthStore } from '../../store';
import { setStoredToken, setStoredEmail, getStoredToken, isTokenExpired } from '../../lib/auth';
import { asset, HUB_MODE, pageBelongsToSomeoneElse } from '../../lib/hub';
import { afterLogin, rememberDestination } from '../../lib/after-password-change';
import { apiClient, apiErrorCode } from '../../lib/api-client';
import { SUSPENDED_CODE } from '../../lib/suspended';
import { Check, Lock, Mail, Loader2, Eye, EyeOff, Building2, ChevronRight, ArrowLeft, Smartphone } from 'lucide-react';
import { Button } from '../../components/ui/brand';
import { effectiveProductKeys, type InstalledProduct } from '../../features/hub/tools';
import { landingPath } from '../../features/hub/home';
import { cn } from '../../lib/cn';
import { isOutdatedBrowser, OUTDATED_BROWSER_NOTE } from '../../lib/browser-support';
import { ROLE_LABEL, workspacesFromError, type WorkspaceOption } from '../../lib/workspaces';
import {
  cleanCode,
  forgetRememberToken,
  loginStepFromError,
  noteRecoveryCodeUsed,
  readRememberToken,
  rememberFromAnswer,
  saveRememberToken,
} from '../../features/account/two-step';
import { passwordResetAvailable } from '../../features/account/password-reset';

const loginSchema = z.object({
  email: z.string().email('Please enter a valid email address'),
  password: z.string().min(1, 'Password is required'),
});

type LoginFormValues = z.infer<typeof loginSchema>;

const noSubscribe = () => () => {};

function OutdatedBrowserNote() {
  const outdated = useSyncExternalStore(noSubscribe, () => isOutdatedBrowser(), () => false);
  if (!outdated) return null;
  return (
    <p role="note" className="mt-4 rounded-[10px] border border-line bg-card px-3 py-2 text-xs font-medium text-ink-2">
      {OUTDATED_BROWSER_NOTE}
    </p>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const setToken = useAuthStore((s) => s.setToken);
  const [isLoading, setIsLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [isCheckingAuth, setIsCheckingAuth] = useState(true);
  // Set when the account belongs to more than one clinic.
  const [workspaces, setWorkspaces] = useState<WorkspaceOption[] | null>(null);
  const [pendingClinicId, setPendingClinicId] = useState<string | null>(null);
  const [sessionEnded, setSessionEnded] = useState(false);
  // MAIL-a: "Forgot password?" only when the server says it can send mail.
  const [resetAvailable, setResetAvailable] = useState(false);
  const [passwordChanged, setPasswordChanged] = useState(false);
  // AUTH-b: two-step sign-in. `challenge` asks for a code; `verified` is the
  // answer after the code that only still needs a clinic chosen.
  const [challenge, setChallenge] = useState<string | null>(null);
  const [verified, setVerified] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);
  const [codeError, setCodeError] = useState<string | null>(null);
  // AUTH-b round 2: "Remember this computer for 30 days" (not ticked by default).
  const [rememberComputer, setRememberComputer] = useState(false);
  // Stays under the form until the next try (a toast is gone after a few seconds).
  const [loginError, setLoginError] = useState<string | null>(null);
  // LIVE-D26: ?next= is a page of the last person in this tab, not of the one who signed in.
  const someoneElsesPage = React.useRef(false);

  // After sign-in: back to the tool that sent the user here (hub mode,
  // ?next=/posture/...), else the CRM dashboard.
  const goNext = React.useCallback(() => {
    // D-045: a temporary password must be changed in the CRM first, whatever tool the user came from.
    // The tool address is kept and opened once the password is changed.
    // AUTH-b: the same for a clinic that asks for two-step sign-in not set up yet.
    const { mustChangePassword, twoStepSetupRequired } = useAuthStore.getState();
    const forced = mustChangePassword || twoStepSetupRequired;
    const { goTo, remember } = afterLogin({
      forced,
      hubMode: HUB_MODE,
      next: someoneElsesPage.current ? null : new URLSearchParams(window.location.search).get('next'),
    });
    if (forced) rememberDestination(remember);
    if (goTo) {
      // Another tool is another Next app: full page load, not router.
      window.location.replace(goTo);
      return;
    }
    // Fallback: a clinic without CRM lands on Home; if the plan cannot be read, the dashboard as before.
    void (async () => {
      let target: string = '/dashboard';
      try {
        const res = await apiClient.get('/marketplace/installed');
        const rows = (res.data?.data ?? res.data ?? []) as InstalledProduct[];
        target = landingPath(effectiveProductKeys(rows));
      } catch {
        // unknown plan: do not redirect away from the dashboard
      }
      router.replace(target);
    })();
  }, [router]);

  useEffect(() => {
    const token = getStoredToken();
    if (token && !isTokenExpired(token)) {
      // AUTH-b: already signed in and sent here with ?next=<tool>: if the clinic asks for
      // two-step setup first, stay in the CRM (setup screen) and keep the tool for after.
      void (async () => {
        try {
          const res = await apiClient.get('/two-step');
          const required = (res.data?.data ?? res.data)?.setup_required;
          if (typeof required === 'boolean') useAuthStore.getState().setTwoStepSetupRequired(required);
        } catch {
          // An older backend or a network hiccup: go on as before.
        }
        goNext();
      })();
      return;
    }
    setSessionEnded(new URLSearchParams(window.location.search).get('expired') === '1');
    setPasswordChanged(new URLSearchParams(window.location.search).get('reset') === '1');
    setIsCheckingAuth(false);
  }, [goNext]);

  useEffect(() => {
    if (isCheckingAuth) return;
    let current = true;
    void passwordResetAvailable().then((ok) => {
      if (current) setResetAvailable(ok);
    });
    return () => {
      current = false;
    };
  }, [isCheckingAuth]);

  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
  });

  const signIn = async (data: LoginFormValues, clinicId?: string) => {
    // Direct POST to /auth/login sending plaintext credentials matching backend verification
    // A remembered computer skips only the code; the password is always sent and checked.
    const remembered = readRememberToken(data.email);
    let res;
    try {
      res = await apiClient.post('/auth/login', {
        email: data.email.trim(),
        password: data.password,
        ...(clinicId ? { clinic_id: clinicId } : {}),
        ...(remembered ? { remember_token: remembered } : {}),
      });
    } catch (err) {
      // Asked for the code although this computer was remembered: it no longer counts here.
      if (remembered && loginStepFromError(err)?.code === 'TWO_STEP_CODE_REQUIRED') forgetRememberToken(data.email);
      throw err;
    }
    noteRecoveryCodeUsed(false);
    await finishSignIn(res, data.email.trim());
  };

  const finishSignIn = async (res: { data?: any }, email: string) => {
    const token = res.data?.access_token || res.data?.data?.access_token;
    if (!token) {
      throw new Error('Invalid authentication response from server.');
    }

    // Before the first request of the new person, which notes them as the owner of this tab.
    someoneElsesPage.current = pageBelongsToSomeoneElse(token);
    setStoredToken(token);
    setStoredEmail(email);
    setToken(token);
    // D-045: the flag comes with the login answer; /auth/me repeats it.
    const mustChange = res.data?.must_change_password ?? res.data?.data?.must_change_password ?? res.data?.user?.must_change_password;
    if (typeof mustChange === 'boolean') useAuthStore.getState().setMustChangePassword(mustChange);
    // AUTH-b: the clinic asks for two-step sign-in and it is not on yet: the setup screen comes first.
    const twoStepSetup = res.data?.two_step_setup_required ?? res.data?.data?.two_step_setup_required;
    if (typeof twoStepSetup === 'boolean') useAuthStore.getState().setTwoStepSetupRequired(twoStepSetup);
    await useAuthStore.getState().fetchMe();
    toast.success('Successfully logged in');
    goNext();
  };

  const onSubmit = async (data: LoginFormValues) => {
    setIsLoading(true);
    setLoginError(null);
    try {
      await signIn(data);
    } catch (err: unknown) {
      const options = workspacesFromError(err);
      if (options) {
        // Not a failure: the account belongs to several clinics.
        setWorkspaces(options);
        return;
      }
      const step = loginStepFromError(err);
      if (step?.code === 'TWO_STEP_CODE_REQUIRED') {
        // Not a failure: the password was right, now the code from the app.
        setChallenge(step.challenge);
        setCode('');
        setUseRecovery(false);
        setRememberComputer(false);
        setCodeError(null);
        return;
      }
      // U4: a paused clinic gets the full-page screen, not a toast.
      if (apiErrorCode(err) === SUSPENDED_CODE) return;
      console.error('Login error:', err);
      const errorMessage =
        err instanceof Error ? err.message : 'Login failed. Please check your credentials.';
      setLoginError(errorMessage);
    } finally {
      setIsLoading(false);
    }
  };

  const chooseWorkspace = async (clinicId: string) => {
    setPendingClinicId(clinicId);
    setLoginError(null);
    try {
      if (verified) {
        const res = await apiClient.post('/auth/login/code', { challenge_token: verified, clinic_id: clinicId });
        await finishSignIn(res, getValues().email.trim());
        return;
      }
      await signIn(getValues(), clinicId);
    } catch (err: unknown) {
      if (apiErrorCode(err) === SUSPENDED_CODE) return;
      if (apiErrorCode(err) === 'SIGN_IN_AGAIN') {
        startOver();
        setLoginError('Please sign in again.');
        return;
      }
      console.error('Login error:', err);
      setLoginError(err instanceof Error ? err.message : 'Could not open this clinic.');
    } finally {
      setPendingClinicId(null);
    }
  };

  const startOver = () => {
    setLoginError(null);
    setChallenge(null);
    setVerified(null);
    setWorkspaces(null);
    setCode('');
    setCodeError(null);
  };

  const keepRemembered = (body: unknown) => {
    const remembered = rememberFromAnswer(body);
    if (remembered) saveRememberToken(getValues().email, remembered.token, remembered.until);
  };

  const submitCode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!challenge) return;
    setIsLoading(true);
    setCodeError(null);
    try {
      const res = await apiClient.post('/auth/login/code', {
        challenge_token: challenge,
        // Never remembered when a recovery code is used.
        ...(useRecovery ? { recovery_code: code.trim() } : { code, remember: rememberComputer }),
      });
      keepRemembered(res.data);
      noteRecoveryCodeUsed(useRecovery);
      await finishSignIn(res, getValues().email.trim());
    } catch (err: unknown) {
      const options = workspacesFromError(err);
      const step = loginStepFromError(err);
      if (options && step) {
        keepRemembered((err as { response?: { data?: unknown } })?.response?.data);
        noteRecoveryCodeUsed(useRecovery);
        // Code accepted; the account belongs to several clinics. No second code needed.
        setVerified(step.challenge);
        setChallenge(null);
        setWorkspaces(options);
        return;
      }
      if (apiErrorCode(err) === SUSPENDED_CODE) return;
      if (apiErrorCode(err) === 'SIGN_IN_AGAIN') {
        startOver();
        setLoginError('Please sign in again.');
        return;
      }
      setCode('');
      setCodeError(err instanceof Error ? err.message : 'That code did not work. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  const codeReady = useRecovery ? code.trim().length >= 10 : code.length === 6;

  if (isCheckingAuth) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-midnight">
        <div className="flex items-center gap-3 text-lime">
          <Loader2 className="h-6 w-6 animate-spin" />
          <span className="text-sm font-medium">Verifying session...</span>
        </div>
      </div>
    );
  }

  const loginProblem = loginError ? (
    <p role="alert" className="text-sm font-medium text-danger" data-testid="login-error">
      {loginError}
    </p>
  ) : null;

  const fieldClass =
    'h-11 w-full rounded-[10px] border border-line bg-card pl-10 text-sm text-ink placeholder:text-slate-400 transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15 dark:border-slate-700 dark:bg-slate-900 dark:text-white';

  return (
    <div className="grid min-h-screen bg-canvas lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
      {/* Brand panel */}
      <div className="relative hidden overflow-hidden bg-[radial-gradient(90%_70%_at_0%_100%,rgba(27,74,84,0.95)_0%,rgba(27,74,84,0)_60%),linear-gradient(160deg,#0b1238_0%,#111c4a_55%,#0b1238_100%)] p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <span
          aria-hidden="true"
          className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-gradient-to-br from-fresh to-[#0b665a] opacity-30 blur-2xl"
        />
        <div className="relative flex items-center gap-3">
          <span className="grid h-12 w-12 place-items-center overflow-hidden rounded-[13px] bg-white p-1.5 shadow-[0_0_0_2px_rgba(78,136,143,0.5)]">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
          </span>
          <div>
            <p className="font-display text-lg font-bold tracking-tight">AV Suite</p>
            <p className="text-xs text-[#aab2d6]">Clinic CRM and clinical tools</p>
          </div>
        </div>

        <div className="relative max-w-md space-y-6">
          <h2 className="font-display text-[34px] font-bold leading-tight tracking-tight">
            Your clinic and your clinical tools, <span className="text-lime">one sign-in.</span>
          </h2>
          <ul className="space-y-3 text-sm text-[#c3c9e6]">
            {['Patients, appointments and billing', 'Exercise prescriptions and posture analysis', 'Psychosocial screening'].map(
              (item) => (
                <li key={item} className="flex items-center gap-3">
                  <span className="grid h-6 w-6 place-items-center rounded-full bg-lime/15">
                    <Check className="h-3.5 w-3.5 text-lime" />
                  </span>
                  {item}
                </li>
              ),
            )}
          </ul>
        </div>

        <p className="relative text-xs text-[#7f88b3]">Aarogya Virohan · AV Suite</p>
      </div>

      {/* Form */}
      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-sm">
          <div className="mb-8">
            <span className="mb-5 grid h-11 w-11 place-items-center overflow-hidden rounded-xl bg-white p-1.5 shadow-card lg:hidden">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
            </span>
            <h1 className="font-display text-[28px] font-bold tracking-tight text-ink">Welcome back</h1>
            <p className="mt-1 text-sm text-muted">Sign in to AV Suite</p>
            <OutdatedBrowserNote />
            {sessionEnded && (
              <p role="status" className="mt-4 rounded-[10px] border border-line bg-card px-3 py-2 text-xs font-medium text-ink-2">
                Your session has ended. Please sign in again.
              </p>
            )}
            {passwordChanged && (
              <p role="status" className="mt-4 rounded-[10px] border border-line bg-card px-3 py-2 text-xs font-medium text-ok">
                Your password has been changed. Please sign in with the new password.
              </p>
            )}
          </div>

          {challenge ? (
            <form onSubmit={submitCode} className="space-y-5" noValidate data-testid="login-code-step">
              <div className="flex items-start gap-3">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-grove/10 text-grove">
                  <Smartphone className="h-4 w-4" />
                </span>
                <div>
                  <p className="text-sm font-semibold text-ink">{useRecovery ? 'Enter a recovery code' : 'Enter your code'}</p>
                  <p className="mt-1 text-xs text-muted">
                    {useRecovery
                      ? 'Use one of the recovery codes you saved. Each code works once.'
                      : 'Open your authenticator app and enter the 6-digit code for AV Suite.'}
                  </p>
                </div>
              </div>
              <div>
                <label htmlFor="login-code" className="mb-1.5 block text-xs font-semibold text-ink-2">
                  {useRecovery ? 'Recovery code' : 'Code'}
                </label>
                {useRecovery ? (
                  <input
                    id="login-code"
                    autoComplete="off"
                    autoFocus
                    placeholder="XXXXX-XXXXX"
                    value={code}
                    onChange={(e) => setCode(e.target.value.toUpperCase().slice(0, 20))}
                    className={cn(fieldClass, 'pl-3 pr-3 font-mono')}
                  />
                ) : (
                  <input
                    id="login-code"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    autoFocus
                    placeholder="123456"
                    value={code}
                    onChange={(e) => setCode(cleanCode(e.target.value))}
                    className={cn(fieldClass, 'pl-3 pr-3 text-center font-mono text-lg tracking-[0.3em]')}
                  />
                )}
                {codeError ? (
                  <p role="alert" className="mt-1.5 text-xs font-medium text-danger">
                    {codeError}
                  </p>
                ) : null}
              </div>
              {!useRecovery ? (
                <label className="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm text-ink-2">
                  <input
                    type="checkbox"
                    className="h-4 w-4"
                    checked={rememberComputer}
                    onChange={(e) => setRememberComputer(e.target.checked)}
                  />
                  Remember this computer for 30 days
                </label>
              ) : null}
              <Button type="submit" disabled={isLoading || !codeReady} className="h-11 w-full">
                {isLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                <span>{isLoading ? 'Checking...' : 'Continue'}</span>
              </Button>
              <div className="flex flex-col items-start gap-1">
                <button
                  type="button"
                  onClick={() => {
                    setUseRecovery(!useRecovery);
                    setCode('');
                    setCodeError(null);
                  }}
                  className="min-h-10 cursor-pointer text-xs font-semibold text-grove hover:text-grove-hover"
                >
                  {useRecovery ? 'Use a code from the app' : 'Use a recovery code'}
                </button>
                <button
                  type="button"
                  onClick={startOver}
                  className="flex min-h-10 cursor-pointer items-center gap-1.5 text-xs font-semibold text-muted hover:text-ink"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  <span>Use a different account</span>
                </button>
              </div>
              <p className="text-xs text-muted">Lost your phone? Ask your clinic admin to reset two-step login.</p>
            </form>
          ) : workspaces ? (
            <div className="space-y-4">
              <div>
                <p className="text-sm font-semibold text-ink">Choose a clinic</p>
                <p className="mt-1 text-xs text-muted">This account belongs to more than one clinic.</p>
              </div>
              <ul className="space-y-2">
                {workspaces.map((w) => (
                  <li key={w.clinic_id}>
                    <button
                      type="button"
                      onClick={() => chooseWorkspace(w.clinic_id)}
                      disabled={pendingClinicId !== null}
                      className="flex w-full cursor-pointer items-center gap-3 rounded-[10px] border border-line bg-card px-4 py-3 text-left transition-colors hover:border-grove disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-grove/10 text-grove">
                        <Building2 className="h-4 w-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-semibold text-ink">{w.name}</span>
                        <span className="block text-xs text-muted">{ROLE_LABEL[w.role] ?? w.role}</span>
                      </span>
                      {pendingClinicId === w.clinic_id ? (
                        <Loader2 className="h-4 w-4 animate-spin text-grove" />
                      ) : (
                        <ChevronRight className="h-4 w-4 text-slate-400" />
                      )}
                    </button>
                  </li>
                ))}
              </ul>
              {loginProblem}
              <button
                type="button"
                onClick={startOver}
                disabled={pendingClinicId !== null}
                className="flex cursor-pointer items-center gap-1.5 text-xs font-semibold text-grove hover:text-grove-hover disabled:opacity-60"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                <span>Use a different account</span>
              </button>
            </div>
          ) : (
            <form onSubmit={handleSubmit(onSubmit)} className="space-y-5" noValidate>
              <div>
                <label htmlFor="login-email" className="mb-1.5 block text-xs font-semibold text-ink-2">
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    id="login-email"
                    {...register('email')}
                    type="email"
                    autoComplete="email"
                    placeholder="you@clinic.com"
                    aria-invalid={!!errors.email}
                    className={cn(fieldClass, 'pr-4', errors.email && 'border-danger')}
                  />
                </div>
                {errors.email && <p className="mt-1.5 text-xs font-medium text-danger">{errors.email.message}</p>}
              </div>

              <div className="relative">
                <label htmlFor="login-password" className="mb-1.5 block text-xs font-semibold text-ink-2">
                  Password
                </label>
                <div className="relative">
                  <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    id="login-password"
                    {...register('password')}
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    placeholder="••••••••"
                    aria-invalid={!!errors.password}
                    className={cn(fieldClass, 'pr-11', errors.password && 'border-danger')}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 cursor-pointer text-slate-400 transition-colors hover:text-ink"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                {errors.password && <p className="mt-1.5 text-xs font-medium text-danger">{errors.password.message}</p>}
                {/* Placed over the label row, so the form does not move when it appears. */}
                {resetAvailable && (
                  <Link
                    href="/forgot-password"
                    className="absolute -top-[18px] right-0 flex h-10 items-end pb-1.5 text-xs font-semibold text-grove hover:text-grove-hover"
                  >
                    Forgot password?
                  </Link>
                )}
              </div>

              <Button type="submit" disabled={isLoading} className="h-11 w-full">
                {isLoading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>Signing in...</span>
                  </>
                ) : (
                  <span>Sign in</span>
                )}
              </Button>
              {loginProblem}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
