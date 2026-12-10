import { describe, expect, it } from 'vitest';
import { activeNav, homePath, NAV_ITEMS, OLD_URLS, visibleNav } from './nav';

const ALL = ['patients.view', 'screening.view', 'screening.assign', 'screening.aggregates', 'screening.configure'];

describe('nav config', () => {
  it('has the five items in the decided order with the decided names', () => {
    expect(NAV_ITEMS.map((n) => n.label)).toEqual(['Patients', 'To review', 'Links', 'Clinic stats', 'Settings']);
  });

  it('keeps today\'s capability on every item', () => {
    expect(Object.fromEntries(NAV_ITEMS.map((n) => [n.label, n.capability]))).toEqual({
      Patients: 'patients.view',
      'To review': 'screening.view',
      Links: 'screening.assign',
      'Clinic stats': 'screening.aggregates',
      Settings: 'screening.configure',
    });
  });

  it('shows only the items a user holds the capability for, in order', () => {
    expect(visibleNav(ALL).map((n) => n.label)).toEqual(['Patients', 'To review', 'Links', 'Clinic stats', 'Settings']);
    expect(visibleNav(['patients.view', 'screening.assign']).map((n) => n.label)).toEqual(['Patients', 'Links']);
    expect(visibleNav(['screening.aggregates']).map((n) => n.label)).toEqual(['Clinic stats']);
    expect(visibleNav([])).toEqual([]);
  });

  it('keeps every old URL working and pointing at the same screen', () => {
    expect(OLD_URLS).toEqual({
      '/sessions': 'To review',
      '/links': 'Links',
      '/reports': 'Clinic stats',
      '/patients': 'Patients',
      '/settings': 'Settings',
    });
    for (const [url, label] of Object.entries(OLD_URLS)) {
      expect(NAV_ITEMS.find((n) => n.href === url)?.label).toBe(label);
    }
  });

  it('highlights the right item for detail pages, including the CRM hand-off URL', () => {
    expect(activeNav('/patients/1b2c')?.label).toBe('Patients');
    expect(activeNav('/sessions/9')?.label).toBe('To review');
    expect(activeNav('/reports')?.label).toBe('Clinic stats');
    expect(activeNav('/nowhere')).toBeNull();
  });
});

describe('home page', () => {
  it('is the first nav item the user can see', () => {
    expect(homePath(ALL)).toBe('/patients');
    expect(homePath(['screening.view', 'screening.assign'])).toBe('/sessions');
    expect(homePath(['screening.assign'])).toBe('/links');
    expect(homePath(['screening.configure', 'screening.aggregates'])).toBe('/reports');
  });

  it('falls back to Patients (which explains the missing access) when nothing is allowed', () => {
    expect(homePath([])).toBe('/patients');
  });
});
