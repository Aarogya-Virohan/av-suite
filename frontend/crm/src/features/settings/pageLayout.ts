import { useSyncExternalStore } from 'react';

export type TabKey = 'clinic' | 'fees' | 'users' | 'audit' | 'account';

/** Between a phone (cards) and a wide screen the five columns do not fit next to the sidebar. */
const NARROW_TABLE = '(min-width: 768px) and (max-width: 1279px)';

export function useNarrowTable(): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const query = window.matchMedia?.(NARROW_TABLE);
      query?.addEventListener('change', onChange);
      return () => query?.removeEventListener('change', onChange);
    },
    () => !!window.matchMedia?.(NARROW_TABLE).matches,
    () => false,
  );
}

/** Heading and line below it, naming only what this person has here (CRM-18). */
export function settingsHeading(tabs: TabKey[]): { title: string; subtitle: string } {
  const has = (key: TabKey) => tabs.includes(key);
  if (!has('clinic') && !has('fees') && !has('users') && !has('audit')) {
    return { title: 'My account', subtitle: 'Your password and sign-in' };
  }
  const parts = [
    has('clinic') && 'clinic branding',
    has('fees') && 'fee list',
    has('users') && 'users',
    has('audit') && 'audit log',
    'your account',
  ].filter((part): part is string => !!part);
  const text = `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;
  return { title: 'Clinic Settings', subtitle: text.charAt(0).toUpperCase() + text.slice(1) };
}

/** An email cut where a line may end: after "@" and after ".". */
export const emailParts = (email: string): string[] => email.match(/[^@.]*[@.]|[^@.]+/g) ?? [];

/** The tabs a link can open; the others start fresh, as ever. */
export function tabFromAddress(tab: string | null): TabKey | null {
  return tab === 'account' || tab === 'audit' ? tab : null;
}

/**
 * Keeps the audit log's address while it is open, and takes its filters away when it is left.
 * replaceState and not the router: the router asks the server for the page again, and if that
 * fails it reloads the page, with whatever was typed in Clinic & Branding.
 */
export function writeTabToAddress(tab: TabKey): void {
  const { pathname, search, hash } = window.location;
  const params = new URLSearchParams(search);
  if (tab === 'audit') {
    params.set('tab', 'audit');
  } else {
    for (const key of [...params.keys()]) if (key.startsWith('audit_')) params.delete(key);
    if (params.get('tab') !== tab) params.delete('tab');
  }
  const query = params.toString();
  if (query !== new URLSearchParams(search).toString()) {
    window.history.replaceState(null, '', `${pathname}${query ? `?${query}` : ''}${hash}`);
  }
}
