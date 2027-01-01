'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  LayoutDashboard,
  House,
  Users,
  Calendar,
  BarChart3,
  CreditCard,
  UserPlus,
  Stethoscope,
  Trash2,
  Settings,
  ChevronLeft,
  ChevronRight,
  LogOut,
  Dumbbell,
  PersonStanding,
  ClipboardList,
  Lock,
  UserCircle,
  MessageSquareText,
} from 'lucide-react';
import { useAuthStore, useUiStore } from '../../store';
import { canAccessModule, hasCapability, ModuleVisibility, usePermissionSubscription } from '../../config/permissions';
import { useClinicSettings } from '../../features/settings/api';
import { cn } from '../../lib/cn';
import { WorkspaceCard } from './WorkspaceSwitcher';
import { ROLE_LABEL } from '../../lib/workspaces';
import { asset } from '../../lib/hub';
import { TOOLS, TOOL_STATE_TEXT, useEnabledProducts, visibleToolState, type ToolDef } from '../../features/hub/tools';
import { crmOnlyNavHidden } from '../../features/hub/home';
import { assistantAccessState, fetchAetherStatus } from '../../features/assistant/api';

const TOOL_ICONS: Record<ToolDef['key'], React.ElementType> = {
  exercises: Dumbbell,
  posture: PersonStanding,
  screening: ClipboardList,
};

interface NavItem {
  label: string;
  href: string;
  moduleKey: keyof ModuleVisibility | 'home' | 'assistant';
  icon: React.ElementType;
  /** Path prefix that marks the item active, when href carries a query. */
  activePath?: string;
}

interface NavSection {
  label: string;
  items: NavItem[];
}

// Same items, routes and permission keys as before, grouped into sections.
const NAV_SECTIONS: NavSection[] = [
  {
    label: 'Clinic',
    items: [
      { label: 'Home', href: '/home', moduleKey: 'home', icon: House },
      { label: 'Dashboard', href: '/dashboard', moduleKey: 'dashboard', icon: LayoutDashboard },
      { label: 'Patients', href: '/patients', moduleKey: 'patients', icon: Users },
      { label: 'Appointments', href: '/appointments', moduleKey: 'appointments', icon: Calendar },
      { label: 'Leads', href: '/leads', moduleKey: 'leads', icon: UserPlus },
      { label: 'Billing', href: '/billing', moduleKey: 'billing', icon: CreditCard },
      { label: 'Analytics', href: '/analytics', moduleKey: 'analytics', icon: BarChart3 },
      { label: 'Assistant', href: '/assistant', moduleKey: 'assistant', icon: MessageSquareText },
    ],
  },
  {
    label: 'Manage',
    items: [
      { label: 'Therapists', href: '/therapists', moduleKey: 'therapists', icon: Stethoscope },
      { label: 'Recycle Bin', href: '/recycle-bin', moduleKey: 'recycleBin', icon: Trash2 },
      { label: 'Settings', href: '/settings', moduleKey: 'settings', icon: Settings },
    ],
  },
];

function roleLabel(role: string | null | undefined): string {
  if (!role) return 'Member';
  return ROLE_LABEL[role] ?? role;
}

export function SidebarNavigation() {
  usePermissionSubscription(); // see Decisions.md D-013
  const pathname = usePathname();
  const role = useAuthStore((s) => s.role);
  const clinic = useAuthStore((s) => s.clinic);
  const logout = useAuthStore((s) => s.logout);
  const { isSidebarOpen, toggleSidebar, setSidebarOpen } = useUiStore();
  // On phones the sidebar is an overlay; picking a page closes it.
  const closeOnPhone = () => {
    if (window.matchMedia('(max-width: 767px)').matches) setSidebarOpen(false);
  };
  const { data: clinicSettings } = useClinicSettings(hasCapability('settings.view')); // L-29
  const capabilities = useAuthStore((s) => s.capabilities);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const { data: enabledProducts } = useEnabledProducts(isAuthenticated);
  const [available, setAvailable] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchAetherStatus()
      .then((status) => {
        if (!cancelled) setAvailable(Boolean(status.available));
      })
      .catch(() => {
        // Keep available unknown so the link stays hidden until the status
        // endpoint can be reached; it will be rechecked on next load.
        if (!cancelled) setAvailable(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const effectiveClinic = clinic || clinicSettings;
  const clinicName = effectiveClinic?.name || 'Your clinic';
  const sections = NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.filter(
      (item) => {
        // Home is open to every signed-in user; CRM-only pages go when CRM is not in the plan.
        if (item.moduleKey === 'home') return true;
        if (item.moduleKey === 'assistant') {
          return (
            assistantAccessState(capabilities, available) === 'available' &&
            !crmOnlyNavHidden('dashboard', enabledProducts)
          );
        }
        return canAccessModule(item.moduleKey) && !crmOnlyNavHidden(item.moduleKey, enabledProducts);
      },
    ),
  })).filter((section) => section.items.length > 0);
  // D-045: staff without Settings access still reach My account (change password).
  if (!canAccessModule('settings')) {
    const mine: NavItem = { label: 'My account', href: '/settings?tab=account', activePath: '/settings', moduleKey: 'settings', icon: UserCircle };
    const manage = sections.find((section) => section.label === 'Manage');
    if (manage) manage.items.push(mine);
    else sections.push({ label: 'Manage', items: [mine] });
  }

  return (
    <aside
      className={cn(
        'fixed bottom-0 left-0 top-0 z-30 flex flex-col overflow-hidden bg-[var(--brand-navy)] text-white transition-all duration-200',
        // Phones: hidden when closed, overlay when open. Desktop: 64 / 16 as before.
        isSidebarOpen ? 'w-64 translate-x-0' : 'w-16 -translate-x-full md:translate-x-0',
      )}
    >
      {/* Brand glow, taken from the website banner. Sits above the clinic's
          branding colour so a custom colour still shows through. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_55%_at_0%_100%,rgba(27,74,84,0.9)_0%,rgba(27,74,84,0)_60%)]"
      />

      {/* Header / Logo: always the AV Suite mark; the clinic logo sits in the top bar (D-030). */}
      <div className={cn('relative flex h-[72px] items-center gap-3', isSidebarOpen ? 'px-4' : 'justify-center px-2')}>
        <span className="grid h-10 w-10 shrink-0 place-items-center overflow-hidden rounded-[11px] bg-white p-1 shadow-[0_0_0_2px_rgba(78,136,143,0.5),0_4px_14px_rgba(0,0,0,0.25)]">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={asset('/brand/av-logo-mark.png')} alt="AV Suite" className="h-full w-full object-contain" />
        </span>
        {isSidebarOpen && (
          <div className="min-w-0 flex-1">
            <p className="truncate font-display text-base font-bold tracking-tight">AV Suite</p>
            <p className="text-[11px] font-medium text-[#aab2d6]">Clinic CRM</p>
          </div>
        )}
        <button
          onClick={toggleSidebar}
          className={cn(
            'cursor-pointer rounded-md p-1 text-[#aab2d6] hover:bg-white/10 hover:text-white',
            // Phones: a 40 px tap target (the icon stays the same size).
            'max-md:grid max-md:min-h-10 max-md:min-w-10 max-md:place-items-center',
            // z-10: when collapsed the button sits over the nav list, which
            // otherwise paints on top of it and swallows the click.
            !isSidebarOpen && 'absolute -right-0 top-[76px] z-10',
          )}
          aria-label="Toggle Sidebar"
        >
          {isSidebarOpen ? <ChevronLeft className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </button>
      </div>

      {/* Nav List */}
      <nav className={cn('relative flex-1 overflow-y-auto pb-3', isSidebarOpen ? 'px-3' : 'px-2 pt-6')}>
        {sections.map((section) => (
          <div key={section.label}>
            {isSidebarOpen && (
              <p className="px-3 pb-2 pt-4 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-[#7fb3b8]">
                {section.label}
              </p>
            )}
            <div className="space-y-0.5">
              {section.items.map((item) => {
                const Icon = item.icon;
                const isActive = pathname.startsWith(item.activePath ?? item.href);

                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={isActive ? 'page' : undefined}
                    onClick={closeOnPhone}
                    className={cn(
                      'relative flex items-center gap-3 rounded-[9px] px-3 py-2.5 text-sm font-medium transition-colors max-md:min-h-10',
                      isActive
                        ? 'bg-gradient-to-r from-lime/15 to-lime/[0.02] font-semibold text-white'
                        : 'text-[#c3c9e6] hover:bg-white/[0.07] hover:text-white',
                      !isSidebarOpen && 'justify-center px-0',
                    )}
                    title={!isSidebarOpen ? item.label : undefined}
                  >
                    {isActive && (
                      <span
                        aria-hidden="true"
                        className={cn(
                          'absolute bottom-2 top-2 w-[3px] rounded-r bg-lime shadow-[0_0_12px_rgba(193,255,114,0.6)]',
                          isSidebarOpen ? '-left-3' : '-left-2',
                        )}
                      />
                    )}
                    <Icon className={cn('h-[18px] w-[18px] shrink-0', isActive && 'text-lime')} strokeWidth={1.8} />
                    {isSidebarOpen && <span>{item.label}</span>}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}

        {/* HUB-3: clinical tools. Granted ones open (same login); the rest
            stay visible but disabled with the reason. */}
        <div data-testid="hub-tools">
          {isSidebarOpen && (
            <p className="px-3 pb-2 pt-4 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-[#7fb3b8]">
              Tools
            </p>
          )}
          <div className={cn('space-y-0.5', !isSidebarOpen && 'mt-3 border-t border-white/10 pt-3')}>
            {TOOLS.map((tool) => {
              const Icon = TOOL_ICONS[tool.key];
              const state = visibleToolState(tool, enabledProducts, capabilities);
              if (!state) return null;
              if (state.kind === 'open') {
                return (
                  <a
                    key={tool.key}
                    href={state.href}
                    data-tool={tool.key}
                    className={cn(
                      'relative flex items-center gap-3 rounded-[9px] px-3 py-2.5 text-sm font-medium text-[#c3c9e6] transition-colors hover:bg-white/[0.07] hover:text-white max-md:min-h-10',
                      !isSidebarOpen && 'justify-center px-0',
                    )}
                    title={!isSidebarOpen ? tool.label : undefined}
                  >
                    <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.8} />
                    {isSidebarOpen && <span>{tool.label}</span>}
                  </a>
                );
              }
              const reason = TOOL_STATE_TEXT['no-access'];
              return (
                <div
                  key={tool.key}
                  data-tool={tool.key}
                  aria-disabled="true"
                  title={`${tool.label}: ${reason}`}
                  className={cn(
                    'flex cursor-not-allowed items-center gap-3 rounded-[9px] px-3 py-2 text-sm font-medium text-[#c3c9e6] opacity-50 max-md:min-h-10',
                    !isSidebarOpen && 'justify-center px-0',
                  )}
                >
                  <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.8} />
                  {isSidebarOpen && (
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{tool.label}</span>
                      <span className="flex items-center gap-1 text-[10.5px] font-normal text-[#aab2d6]">
                        <Lock className="h-3 w-3" />
                        {reason}
                      </span>
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </nav>

      {/* Clinic + Sign out */}
      <div className={cn('relative border-t border-white/10', isSidebarOpen ? 'p-3' : 'p-2')}>
        {isSidebarOpen ? (
          <WorkspaceCard clinicName={clinicName} roleText={roleLabel(role)} />
        ) : (
          <button
            onClick={() => {
              logout();
              window.location.replace(asset('/login'));
            }}
            className="flex w-full cursor-pointer justify-center rounded-[9px] py-2.5 text-[#ffb4a8] transition-colors hover:bg-white/10"
            title="Sign out"
            aria-label="Sign out"
          >
            <LogOut className="h-[18px] w-[18px]" />
          </button>
        )}
      </div>
    </aside>
  );
}
