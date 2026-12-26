'use client';

import React from 'react';
import { LogOut } from 'lucide-react';
import { AvBrand, ClinicBrand } from '../layout/ClinicBrand';
import { PaymentBanner } from '../layout/PaymentBanner';
import { useAuthStore } from '../../store';
import { useClinicSettings } from '../../features/settings/api';
import { hasCapability } from '../../config/permissions';
import { asset } from '../../lib/hub';

/** Light page shell for App Home: clinic brand left, AV Suite right, sign out. No CRM sidebar. */
export function HomeShell({ children }: { children: React.ReactNode }) {
  const clinic = useAuthStore((s) => s.clinic);
  const logout = useAuthStore((s) => s.logout);
  const { data: clinicSettings } = useClinicSettings(hasCapability('settings.view'));
  const effectiveClinic = clinic || clinicSettings;

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="sticky top-0 z-10 flex h-16 items-center gap-3 border-b border-line bg-canvas/85 px-4 backdrop-blur md:gap-4 md:px-8">
        <ClinicBrand logoUrl={effectiveClinic?.branding_logo_url} name={effectiveClinic?.name} />
        <div className="flex-1" />
        <AvBrand />
        <button
          type="button"
          onClick={() => {
            logout();
            window.location.replace(asset('/login'));
          }}
          aria-label="Sign out"
          title="Sign out"
          className="grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-[10px] border border-line bg-card text-ink-2 transition-colors hover:border-teal-300"
        >
          <LogOut className="h-[18px] w-[18px]" />
        </button>
      </header>
      <main className="mx-auto w-full max-w-5xl space-y-6 px-4 py-6 md:px-8 md:py-8">
        <PaymentBanner />
        {children}
      </main>
    </div>
  );
}
