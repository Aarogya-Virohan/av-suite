import { describe, expect, it } from 'vitest';
import { patientSections, type PatientSection } from './patient-sections';

const none = { openRequest: false, consentWithdrawn: false };
const THERAPIST = ['patients.view', 'screening.view', 'screening.assign', 'screening.refer'];

describe('patient page sections', () => {
  it('are in the fixed order for a provider who can do everything', () => {
    const caps = [...THERAPIST, 'screening.delete'];
    expect(patientSections(caps, { openRequest: true, consentWithdrawn: false })).toEqual<PatientSection[]>([
      'header', 'action', 'latest', 'trend', 'history', 'schedules', 'shared', 'referrals', 'delete',
    ]);
  });

  it('hides Action needed unless a request is open or consent is withdrawn', () => {
    expect(patientSections(THERAPIST, none)).not.toContain('action');
    expect(patientSections(THERAPIST, { openRequest: true, consentWithdrawn: false })).toContain('action');
    expect(patientSections(THERAPIST, { openRequest: false, consentWithdrawn: true })).toContain('action');
  });

  it('never shows Action needed to someone who cannot send links', () => {
    expect(patientSections(['patients.view', 'screening.view'], { openRequest: true, consentWithdrawn: true })).not.toContain('action');
  });

  it('gives send-only staff no results, one calm line, their sent links and the schedules', () => {
    expect(patientSections(['patients.view', 'screening.assign'], none)).toEqual(['header', 'noResults', 'links', 'schedules']);
  });

  it('shows the sent links only to staff who can send but cannot see results', () => {
    expect(patientSections(THERAPIST, none)).not.toContain('links');
    expect(patientSections(['patients.view', 'screening.view'], none)).not.toContain('links');
    expect(patientSections(['patients.view', 'patients.create'], none)).not.toContain('links');
  });

  it('shows front desk without view or assign only the header and the calm line', () => {
    expect(patientSections(['patients.view', 'patients.create'], none)).toEqual(['header', 'noResults']);
  });

  it('shows a viewer without assign results but no schedules and no action box', () => {
    expect(patientSections(['patients.view', 'screening.view'], { openRequest: true, consentWithdrawn: true })).toEqual([
      'header', 'latest', 'trend', 'history', 'shared', 'referrals',
    ]);
  });

  it('shows delete only with screening.delete, and always last', () => {
    expect(patientSections(THERAPIST, none)).not.toContain('delete');
    const withDelete = patientSections([...THERAPIST, 'screening.delete'], none);
    expect(withDelete[withDelete.length - 1]).toBe('delete');
    expect(patientSections(['patients.view', 'screening.assign', 'screening.delete'], none).slice(-1)).toEqual(['delete']);
  });
});
