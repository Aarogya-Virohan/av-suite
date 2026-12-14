'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { LayoutGrid, Loader2, LogOut, Store } from 'lucide-react';
import { asset } from '../lib/hub';
import { clearSession } from '../lib/session';

const NAV = [
  { href: '/', label: 'Home', icon: LayoutGrid },
  { href: '/marketplace', label: 'Marketplace', icon: Store },
];

export function Shell({
  clinicName,
  personName,
  title,
  subtitle,
  children,
}: {
  clinicName?: string | null;
  personName?: string | null;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();

  const signOut = () => {
    clearSession();
    router.replace('/login');
  };

  return (
    <div className="min-h-screen pb-24 sm:pb-12">
      <header className="home-band text-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 pt-4 sm:px-8 sm:pt-6">
          <div className="flex min-w-0 items-center gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center overflow-hidden rounded-xl bg-white p-1.5 shadow-[0_0_0_2px_rgba(78,136,143,0.5)]">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
            </span>
            <div className="min-w-0">
              <p className="font-display text-base font-bold leading-tight">AV Suite</p>
              {clinicName && <p className="truncate text-xs text-[#aab2d6]">{clinicName}</p>}
            </div>
          </div>

          <nav aria-label="Main" className="hidden items-center gap-1 rounded-full bg-white/10 p-1 sm:flex">
            {NAV.map(({ href, label, icon: Icon }) => {
              const active = pathname === href;
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={active ? 'page' : undefined}
                  className={`flex items-center gap-2 rounded-full px-4 py-2 text-sm font-semibold transition-colors ${
                    active ? 'bg-white text-midnight' : 'text-white/80 hover:text-white'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {label}
                </Link>
              );
            })}
          </nav>

          <button
            type="button"
            onClick={signOut}
            className="flex cursor-pointer items-center gap-2 rounded-full border border-white/20 px-3 py-2 text-xs font-semibold text-white/90 hover:bg-white/10"
          >
            <LogOut className="h-4 w-4" />
            <span className="hidden sm:inline">Sign out</span>
          </button>
        </div>

        <div className="mx-auto max-w-6xl px-4 pb-16 pt-8 sm:px-8 sm:pb-20 sm:pt-10">
          {personName && <p className="text-sm text-lime">Hello, {personName}</p>}
          <h1 className="mt-1 font-display text-[28px] font-bold leading-tight tracking-tight sm:text-[36px]">{title}</h1>
          {subtitle && <p className="mt-2 max-w-xl text-sm text-[#c3c9e6]">{subtitle}</p>}
        </div>
      </header>

      <main className="mx-auto -mt-10 max-w-6xl px-4 sm:px-8">{children}</main>

      {/* Phone navigation */}
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-20 flex border-t border-line bg-card/95 px-2 pb-[env(safe-area-inset-bottom)] backdrop-blur sm:hidden"
      >
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = pathname === href;
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? 'page' : undefined}
              className={`flex flex-1 flex-col items-center gap-1 py-3 text-xs font-semibold ${active ? 'text-grove' : 'text-muted'}`}
            >
              <Icon className="h-5 w-5" />
              {label}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}

export function CenterNote({ title, text, action }: { title: string; text?: string; action?: React.ReactNode }) {
  return (
    <div className="grid min-h-screen place-items-center bg-canvas p-6">
      <div className="raised w-full max-w-sm p-6 text-center">
        <p className="font-display text-lg font-bold text-ink">{title}</p>
        {text && <p className="mt-2 text-sm text-muted">{text}</p>}
        {action && <div className="mt-5">{action}</div>}
      </div>
    </div>
  );
}

export function Loading({ text = 'Loading...' }: { text?: string }) {
  return (
    <div className="grid min-h-screen place-items-center bg-canvas">
      <div className="flex items-center gap-3 text-grove">
        <Loader2 className="h-5 w-5 animate-spin" />
        <span className="text-sm font-medium">{text}</span>
      </div>
    </div>
  );
}

export function Paused() {
  return <CenterNote title="Your clinic's access is paused" text="Please contact AV support." />;
}
