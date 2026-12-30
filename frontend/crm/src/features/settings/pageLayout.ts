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
