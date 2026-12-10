/**
 * The five places in the staff menu, in the order staff meet them. Each item
 * keeps the capability it always had; the old URLs keep their addresses.
 */
export type NavKey = 'patients' | 'review' | 'links' | 'stats' | 'settings';

export interface NavItem {
  key: NavKey;
  href: string;
  label: string;
  capability: string;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { key: 'patients', href: '/patients', label: 'Patients', capability: 'patients.view' },
  { key: 'review', href: '/sessions', label: 'To review', capability: 'screening.view' },
  { key: 'links', href: '/links', label: 'Links', capability: 'screening.assign' },
  { key: 'stats', href: '/reports', label: 'Clinic stats', capability: 'screening.aggregates' },
  { key: 'settings', href: '/settings', label: 'Settings', capability: 'screening.configure' },
];

/** Addresses people may have bookmarked or been sent from the CRM, and where each one lands. */
export const OLD_URLS: Record<string, string> = {
  '/sessions': 'To review',
  '/links': 'Links',
  '/reports': 'Clinic stats',
  '/patients': 'Patients',
  '/settings': 'Settings',
};

export function visibleNav(capabilities: readonly string[]): NavItem[] {
  return NAV_ITEMS.filter((n) => capabilities.includes(n.capability));
}

/** First menu item the user can open. Patients explains a missing permission, so it is the fallback. */
export function homePath(capabilities: readonly string[]): string {
  return visibleNav(capabilities)[0]?.href ?? '/patients';
}

/** The menu item a page belongs to (a patient or result page belongs to its list). */
export function activeNav(pathname: string): NavItem | null {
  return NAV_ITEMS.find((n) => pathname === n.href || pathname.startsWith(`${n.href}/`)) ?? null;
}
