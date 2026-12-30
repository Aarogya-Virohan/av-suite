import type { Metadata } from 'next';
import Link from 'next/link';
import { AvBrand } from '../components/layout/ClinicBrand';
import { buttonVariants } from '../components/ui/brand';

export const metadata: Metadata = { title: 'Page not found · AV Suite' };

/**
 * Any address that does not exist. Shows nothing about the clinic and asks the server for
 * nothing, so it also works signed out: Home then leads to the sign-in page.
 */
export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink">
      <header className="flex h-16 items-center justify-end border-b border-line px-4 md:px-8">
        <AvBrand />
      </header>
      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-md rounded-2xl border border-line bg-card p-8 text-center shadow-card">
          <h1 className="font-display text-[22px] font-bold tracking-tight">Page not found</h1>
          <p className="mt-2 text-sm text-muted">This page does not exist or has moved. Please check the address.</p>
          <Link href="/home" className={`${buttonVariants()} mt-6`}>
            Go to home page
          </Link>
        </div>
      </main>
    </div>
  );
}
