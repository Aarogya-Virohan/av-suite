import React from 'react';
import { Check } from 'lucide-react';
import { asset } from '../../lib/hub';

/** Field style of the login page. */
export const signInFieldClass =
  'h-11 w-full rounded-[10px] border border-line bg-card text-sm text-ink placeholder:text-slate-400 transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15 dark:border-slate-700 dark:bg-slate-900 dark:text-white';

/** The look of the login page (brand panel and form column) for the pages next to it. */
export function SignInFrame({ title, intro, children }: { title: string; intro: string; children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen bg-canvas lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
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

      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-sm">
          <div className="mb-8">
            <span className="mb-5 grid h-11 w-11 place-items-center overflow-hidden rounded-xl bg-white p-1.5 shadow-card lg:hidden">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
            </span>
            <h1 className="font-display text-[28px] font-bold leading-tight tracking-tight text-ink">{title}</h1>
            <p className="mt-1 text-sm text-muted">{intro}</p>
          </div>
          {children}
        </div>
      </div>
    </div>
  );
}
