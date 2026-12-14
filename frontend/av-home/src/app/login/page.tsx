'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowLeft, Building2, Check, ChevronRight, Eye, EyeOff, Loader2, Lock, Mail } from 'lucide-react';
import { ApiError, SUSPENDED_CODE, WORKSPACE_CHOICE_CODE, type WorkspaceOption } from '../../lib/api';
import { asset } from '../../lib/hub';
import { signIn, validEmail } from '../../lib/login';
import { getToken, tokenExpired } from '../../lib/session';

const ROLE_LABEL: Record<string, string> = { admin: 'Admin', therapist: 'Therapist', front_desk: 'Front Desk' };

export default function LoginPage() {
  const router = useRouter();
  const [checking, setChecking] = useState(true);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<{ email?: string; password?: string; form?: string }>({});
  const [workspaces, setWorkspaces] = useState<WorkspaceOption[] | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    if (!tokenExpired(getToken())) {
      router.replace('/');
      return;
    }
    // Read the address after the first paint (the page is prerendered without it).
    let alive = true;
    void Promise.resolve().then(() => {
      if (!alive) return;
      setEnded(new URLSearchParams(window.location.search).get('expired') === '1');
      setChecking(false);
    });
    return () => {
      alive = false;
    };
  }, [router]);

  const fail = (e: unknown) => {
    const err = e as ApiError;
    if (err.code === WORKSPACE_CHOICE_CODE && err.workspaces && err.workspaces.length > 0) {
      setWorkspaces(err.workspaces);
      return;
    }
    if (err.code === SUSPENDED_CODE) {
      setErrors({ form: "Your clinic's access is paused. Please contact AV support." });
      return;
    }
    setErrors({ form: err.message || 'Could not sign in. Please try again.' });
  };

  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    const next: typeof errors = {};
    if (!validEmail(email)) next.email = 'Please enter a valid email address';
    if (!password) next.password = 'Password is required';
    setErrors(next);
    if (next.email || next.password) return;
    setBusy(true);
    try {
      await signIn(email, password);
      router.replace('/');
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };

  const choose = async (clinicId: string) => {
    setPending(clinicId);
    try {
      await signIn(email, password, clinicId);
      router.replace('/');
    } catch (e) {
      fail(e);
    } finally {
      setPending(null);
    }
  };

  if (checking) {
    return (
      <div className="grid min-h-screen place-items-center bg-midnight">
        <Loader2 className="h-6 w-6 animate-spin text-lime" aria-label="Loading" />
      </div>
    );
  }

  const field =
    'h-12 w-full rounded-xl border border-line bg-white pl-11 text-[15px] text-ink placeholder:text-[#767b93] focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/20';

  return (
    <div className="grid min-h-screen bg-canvas lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div className="home-hero relative hidden overflow-hidden p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <Logo />
        <div className="relative max-w-md">
          <h2 className="font-display text-[38px] font-bold leading-tight tracking-tight">
            Every clinic tool, <span className="text-lime">one home.</span>
          </h2>
          <ul className="mt-8 space-y-3 text-sm text-[#c3c9e6]">
            {['Open CRM, Exercise Library, Posture and Psychosocial from one place', 'See what is new from AV Suite', 'Find more tools in the marketplace'].map((t) => (
              <li key={t} className="flex items-center gap-3">
                <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-lime/15">
                  <Check className="h-3.5 w-3.5 text-lime" />
                </span>
                {t}
              </li>
            ))}
          </ul>
          <div aria-hidden="true" className="pointer-events-none mt-12 flex gap-4">
            {['tile-midnight', 'tile', 'tile-teal'].map((c, i) => (
              <span
                key={c}
                className={`${c} block h-20 w-20 rounded-3xl`}
                style={{ transform: `perspective(600px) rotateY(-18deg) rotateX(8deg) translateY(${i * 10}px)` }}
              />
            ))}
          </div>
        </div>
        <p className="relative text-xs text-[#7f88b3]">Aarogya Virohan · AV Suite</p>
      </div>

      <div className="flex flex-col">
        <div className="home-band px-6 pb-14 pt-8 text-white lg:hidden">
          <Logo />
          <p className="mt-6 font-display text-2xl font-bold">
            Every clinic tool, <span className="text-lime">one home.</span>
          </p>
        </div>
        <div className="-mt-8 flex flex-1 items-start justify-center px-4 pb-10 lg:mt-0 lg:items-center lg:p-10">
          <div className="raised w-full max-w-sm p-6 sm:p-8">
            <h1 className="font-display text-[26px] font-bold tracking-tight text-ink">Welcome back</h1>
            <p className="mt-1 text-sm text-muted">Sign in to AV Suite</p>
            {ended && (
              <p role="status" className="mt-4 rounded-xl border border-line bg-canvas px-3 py-2 text-xs font-medium text-ink-2">
                Your session has ended. Please sign in again.
              </p>
            )}
            {errors.form && (
              <p role="alert" className="mt-4 rounded-xl bg-danger-wash px-3 py-2 text-sm font-medium text-danger">
                {errors.form}
              </p>
            )}

            {workspaces ? (
              <div className="mt-6 space-y-4">
                <div>
                  <p className="text-sm font-semibold text-ink">Choose a clinic</p>
                  <p className="mt-1 text-xs text-muted">This account belongs to more than one clinic.</p>
                </div>
                <ul className="space-y-2">
                  {workspaces.map((w) => (
                    <li key={w.clinic_id}>
                      <button
                        type="button"
                        onClick={() => choose(w.clinic_id)}
                        disabled={pending !== null}
                        className="flex w-full cursor-pointer items-center gap-3 rounded-xl border border-line bg-white px-4 py-3 text-left hover:border-grove disabled:opacity-60"
                      >
                        <span className="grid h-9 w-9 place-items-center rounded-lg bg-grove-wash text-grove">
                          <Building2 className="h-4 w-4" />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-semibold text-ink">{w.name}</span>
                          <span className="block text-xs text-muted">{ROLE_LABEL[w.role] ?? 'Team member'}</span>
                        </span>
                        {pending === w.clinic_id ? <Loader2 className="h-4 w-4 animate-spin text-grove" /> : <ChevronRight className="h-4 w-4 text-muted" />}
                      </button>
                    </li>
                  ))}
                </ul>
                <button
                  type="button"
                  onClick={() => setWorkspaces(null)}
                  disabled={pending !== null}
                  className="flex cursor-pointer items-center gap-1.5 text-xs font-semibold text-grove"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Use a different account
                </button>
              </div>
            ) : (
              <form onSubmit={submit} noValidate className="mt-6 space-y-5">
                <div>
                  <label htmlFor="email" className="mb-1.5 block text-xs font-semibold text-ink-2">
                    Email address
                  </label>
                  <div className="relative">
                    <Mail className="absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                    <input
                      id="email"
                      type="email"
                      autoComplete="email"
                      placeholder="you@clinic.com"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      aria-invalid={!!errors.email}
                      className={`${field} pr-4 ${errors.email ? 'border-danger' : ''}`}
                    />
                  </div>
                  {errors.email && <p className="mt-1.5 text-xs font-medium text-danger">{errors.email}</p>}
                </div>
                <div>
                  <label htmlFor="password" className="mb-1.5 block text-xs font-semibold text-ink-2">
                    Password
                  </label>
                  <div className="relative">
                    <Lock className="absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                    <input
                      id="password"
                      type={show ? 'text' : 'password'}
                      autoComplete="current-password"
                      placeholder="••••••••"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      aria-invalid={!!errors.password}
                      className={`${field} pr-12 ${errors.password ? 'border-danger' : ''}`}
                    />
                    <button
                      type="button"
                      onClick={() => setShow((s) => !s)}
                      aria-label={show ? 'Hide password' : 'Show password'}
                      className="absolute right-3 top-1/2 -translate-y-1/2 cursor-pointer p-1 text-muted hover:text-ink"
                    >
                      {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                  {errors.password && <p className="mt-1.5 text-xs font-medium text-danger">{errors.password}</p>}
                </div>
                <button type="submit" disabled={busy} className="btn-primary flex h-12 w-full cursor-pointer items-center justify-center gap-2 rounded-xl text-[15px] font-semibold">
                  {busy ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Signing in...
                    </>
                  ) : (
                    'Sign in'
                  )}
                </button>
              </form>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function Logo() {
  return (
    <div className="relative flex items-center gap-3">
      <span className="grid h-11 w-11 place-items-center overflow-hidden rounded-xl bg-white p-1.5 shadow-[0_0_0_2px_rgba(78,136,143,0.5)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
      </span>
      <div>
        <p className="font-display text-lg font-bold">AV Suite</p>
        <p className="text-xs text-[#aab2d6]">Aarogya Virohan</p>
      </div>
    </div>
  );
}
