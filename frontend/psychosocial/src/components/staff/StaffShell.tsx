'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useState } from 'react';
import { BarChart3, ClipboardList, LogOut, Menu, Send, ShieldCheck, SlidersHorizontal, Users, X } from 'lucide-react';
import { clearStoredToken } from '@/lib/auth';
import { cn } from '@/lib/cn';
import { Avatar } from '@/components/ui/brand';
import { useMe } from './session-context';
import { asset, redirectToHubLogin, toolUrl } from '@/lib/hub';
import { BackToCrm } from '@/components/BackToCrm';
import { roleLabel } from '@/lib/roles';
import { TOOL_NAMES } from '@/lib/tool-names';
import { useLinkRequests } from '@/components/screening/LinkRequests';
import { usePriority } from '@/components/screening/PriorityReview';
import { activeNav, visibleNav, type NavKey } from '@/lib/nav';

const NAV_ICONS: Record<NavKey, React.ElementType> = {
  patients: Users,
  review: ClipboardList,
  links: Send,
  stats: BarChart3,
  settings: SlidersHorizontal,
};

/** Who may use this tool is set in the CRM (Tool Access); there is no second editor here. */
const crmBase = toolUrl('crm');
const CRM_ACCESS_URL = crmBase ? `${crmBase}/settings` : null;

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const me = useMe();
  const waiting = useLinkRequests().data?.length ?? 0;
  // Same gate and same query as the list on To review.
  const toReview = usePriority(me.capabilities.includes('screening.view')).data?.length ?? 0;
  const current = activeNav(pathname);
  return (
    <nav aria-label="Main" className="space-y-1">
      {visibleNav(me.capabilities).map(({ key, href, label }) => {
        const Icon = NAV_ICONS[key];
        const active = current?.key === key;
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? 'page' : undefined}
            className={cn(
              'flex items-center gap-3 rounded-[10px] px-3 py-2.5 text-sm font-semibold transition-colors',
              active ? 'bg-white/10 text-white' : 'text-[#b9c0e0] hover:bg-white/5 hover:text-white',
            )}
          >
            <Icon className={cn('h-[18px] w-[18px]', active ? 'text-lime' : '')} strokeWidth={1.8} aria-hidden="true" />
            {label}
            {key === 'review' && toReview > 0 ? (
              <span className="ml-auto grid h-5 min-w-5 place-items-center rounded-full bg-lime px-1.5 text-xs font-bold text-midnight">
                {toReview}
                <span className="sr-only"> {toReview === 1 ? 'result' : 'results'} to review</span>
              </span>
            ) : null}
            {key === 'links' && waiting > 0 ? (
              <span className="ml-auto grid h-5 min-w-5 place-items-center rounded-full bg-lime px-1.5 text-xs font-bold text-midnight">
                {waiting}
                <span className="sr-only"> new link {waiting === 1 ? 'request' : 'requests'}</span>
              </span>
            ) : null}
          </Link>
        );
      })}
      {CRM_ACCESS_URL && me.capabilities.includes('permissions.edit') ? (
        <a
          href={CRM_ACCESS_URL}
          data-testid="manage-access-in-crm"
          className="flex items-center gap-3 rounded-[10px] px-3 py-2.5 text-sm font-semibold text-[#b9c0e0] transition-colors hover:bg-white/5 hover:text-white"
        >
          <ShieldCheck className="h-[18px] w-[18px]" strokeWidth={1.8} aria-hidden="true" />
          Manage access in CRM
        </a>
      ) : null}
    </nav>
  );
}

function Brand() {
  const me = useMe();
  return (
    <div className="flex items-center gap-3">
      <span className="grid h-10 w-10 shrink-0 place-items-center overflow-hidden rounded-[11px] bg-white p-1.5 shadow-[0_0_0_2px_rgba(78,136,143,0.5)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
      </span>
      <div className="min-w-0">
        <p className="font-display text-[15px] font-bold leading-tight tracking-tight text-white">{TOOL_NAMES.screening}</p>
        <div
          role="group"
          aria-label={me.active_workspace?.name ?? 'AV Suite'}
          title={me.active_workspace?.name ?? 'AV Suite'}
          className="text-xs leading-tight text-[#aab2d6]"
        >
          <span className="line-clamp-2 [overflow-wrap:anywhere]">{me.active_workspace?.name ?? 'AV Suite'}</span>
        </div>
      </div>
    </div>
  );
}

function UserFooter() {
  const me = useMe();
  const router = useRouter();
  return (
    <div className="flex items-center gap-3 border-t border-white/10 pt-4">
      <Avatar name={me.user.name} size={34} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold text-white">{me.user.name}</p>
        <p className="truncate text-xs text-[#aab2d6]">{roleLabel(me.user.role)}</p>
      </div>
      <button
        type="button"
        onClick={() => {
          clearStoredToken();
          if (!redirectToHubLogin({ keepNext: false })) router.replace('/login');
        }}
        className="grid h-9 w-9 cursor-pointer place-items-center rounded-lg text-[#b9c0e0] transition-colors hover:bg-white/10 hover:text-white"
        aria-label="Sign out"
        title="Sign out"
      >
        <LogOut className="h-4 w-4" />
      </button>
    </div>
  );
}

export function StaffShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const waiting = useLinkRequests().data?.length ?? 0;
  return (
    <div className="min-h-screen bg-canvas lg:grid lg:grid-cols-[248px_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-card px-3 py-2 text-sm font-semibold text-ink focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen flex-col justify-between bg-midnight p-5 lg:flex">
        <div className="space-y-8">
          <Brand />
          <NavLinks />
        </div>
        <UserFooter />
      </aside>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex items-center justify-between gap-3 bg-midnight px-4 py-3 lg:hidden">
        <BackToCrm tone="onDark" />
        <Brand />
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="relative grid h-11 w-11 cursor-pointer place-items-center rounded-lg text-white hover:bg-white/10"
          aria-label={waiting > 0 ? 'Open menu, new link requests waiting' : 'Open menu'}
          aria-expanded={open}
        >
          <Menu className="h-5 w-5" />
          {waiting > 0 ? <span aria-hidden="true" className="absolute right-2 top-2 h-2.5 w-2.5 rounded-full bg-lime" /> : null}
        </button>
      </header>
      {open ? (
        <div className="fixed inset-0 z-40 bg-midnight/55 lg:hidden" onClick={() => setOpen(false)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Menu"
            className="animate-slide-in-right ml-auto flex h-full w-[82%] max-w-xs flex-col justify-between bg-midnight p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="space-y-8">
              <div className="flex items-start justify-between gap-2">
                <Brand />
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  className="grid h-11 w-11 cursor-pointer place-items-center rounded-lg text-white hover:bg-white/10"
                  aria-label="Close menu"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              <NavLinks onNavigate={() => setOpen(false)} />
            </div>
            <UserFooter />
          </div>
        </div>
      ) : null}

      <div className="min-w-0">
        {/* Desktop top bar: way back to the CRM hub (D4). Phones have it in the header above. */}
        <div className="hidden items-center border-b border-line bg-card px-10 py-3 lg:flex">
          <BackToCrm />
        </div>
        <main id="main" className="min-w-0 px-4 py-6 sm:px-6 lg:px-10 lg:py-9">
          <div className="mx-auto max-w-6xl">{children}</div>
        </main>
      </div>
    </div>
  );
}
