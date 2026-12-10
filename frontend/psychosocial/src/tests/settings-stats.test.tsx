// @vitest-environment jsdom
import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CAPS, renderAs } from './harness';
import { called, setRoutes } from './fake-api';
import SettingsPage from '@/app/(staff)/settings/page';
import ReportsPage from '@/app/(staff)/reports/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const settings = {
  thresholds_editable: false,
  instruments: [{
    instrument_id: 'phq9', instrument_version: '1', short_name: 'PHQ-9', name: 'Patient Health Questionnaire', default_repeat_weeks: null,
    updated_at: null, updated_by_name: null, source: 's',
    scales: [{ scale_id: 'phq9', label: 'PHQ-9', max_score: 27, referral_band: 'Moderate', referral_min_score: 10, bands: [{ label: 'Mild', min_score: 5, max_score: 9, refers: false }, { label: 'Moderate', min_score: 10, max_score: 14, refers: true }] }],
    risk_rules: [],
  }],
};
const contacts = [{ id: 'c1', name: 'Dr Iyer', role: 'Psychologist', phone: null, email: null, note: null, archived: false, updated_at: '2026-12-01T10:00:00Z', updated_by_name: null }];
const stats = { date_from: '2026-09-01', date_to: '2026-12-01', min_cell: 5, instruments: [{ instrument_id: 'phq9', short_name: 'PHQ-9', completed: 6, too_few: false, referral: { count: 1, rate_percent: 17, suppressed: false }, scales: [{ scale_id: 'phq9', label: 'PHQ-9', bands: [{ label: 'Mild', count: 3, suppressed: false }] }] }] };

describe('Clinic stats and Settings', () => {
  it('F29 Clinic stats shows for screening.aggregates, names no patient, and is closed without it', async () => {
    setRoutes({ 'GET /psychosocial/aggregates': stats });
    const t = renderAs(<ReportsPage />, CAPS.admin, 'admin');
    expect(await screen.findByRole('heading', { level: 1, name: 'Clinic stats' })).toBeInTheDocument();
    expect(screen.getByText(/No patient is named/)).toBeInTheDocument();
    expect(await screen.findByText('PHQ-9')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Reports' })).toBeNull();
    t.unmount();

    setRoutes({ 'GET /psychosocial/aggregates': stats });
    renderAs(<ReportsPage />, CAPS.therapist);
    expect(await screen.findByText(/don't have access to clinic statistics/)).toBeInTheDocument();
    expect(called('GET', '/psychosocial/aggregates')).toBe(false);
  });

  it('F30 Settings shows default repeat and referral rules for screening.configure only', async () => {
    setRoutes({ 'GET /psychosocial/settings': settings, 'GET /psychosocial/settings/referral-contacts': contacts });
    const t = renderAs(<SettingsPage />, CAPS.admin, 'admin').container;
    expect(t).toBeTruthy();
    expect(await screen.findByText('Default repeat')).toBeInTheDocument();
    expect(await screen.findByText('Referral rules')).toBeInTheDocument();
  });

  it('F22 Settings keeps the referral contacts directory', async () => {
    setRoutes({ 'GET /psychosocial/settings': settings, 'GET /psychosocial/settings/referral-contacts': contacts, 'GET /psychosocial/referral-contacts': contacts });
    renderAs(<SettingsPage />, CAPS.admin, 'admin');
    expect(await screen.findByText('Referral contacts')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /Add contact/ })).toBeInTheDocument();
  });

  it('F30 and F22 nothing of Settings shows without screening.configure', async () => {
    setRoutes({ 'GET /psychosocial/settings': settings });
    renderAs(<SettingsPage />, CAPS.therapist);
    expect(await screen.findByText(/don't have access to screening settings/)).toBeInTheDocument();
    expect(screen.queryByText('Referral contacts')).toBeNull();
    expect(screen.queryByText('Referral rules')).toBeNull();
    expect(called('GET', '/psychosocial/settings')).toBe(false);
  });
});
