import { afterEach, describe, expect, it } from 'vitest';
import { canPerformAction } from './permissions';
import { useAuthStore } from '../store';

const original = useAuthStore.getState().capabilities;
afterEach(() => useAuthStore.setState({ capabilities: original }));

function setCaps(caps: Record<string, string>) {
  useAuthStore.setState({ capabilities: caps as never, role: 'therapist' as never });
}

describe('create and edit are separate (#6, #7, #8)', () => {
  it('patients.create alone: can add, cannot edit', () => {
    setCaps({ 'patients.create': 'all' });
    expect(canPerformAction('createPatient')).toBe(true);
    expect(canPerformAction('editPatient')).toBe(false);
  });
  it('patients.edit alone: can edit, cannot add', () => {
    setCaps({ 'patients.edit': 'all' });
    expect(canPerformAction('createPatient')).toBe(false);
    expect(canPerformAction('editPatient')).toBe(true);
  });
  it('appointments.edit alone does not show Book Visit', () => {
    setCaps({ 'appointments.edit': 'all' });
    expect(canPerformAction('createAppointment')).toBe(false);
    expect(canPerformAction('editAppointment')).toBe(true);
  });
  it('documents.view alone cannot upload', () => {
    setCaps({ 'documents.view': 'all' });
    expect(canPerformAction('uploadDocument')).toBe(false);
    setCaps({ 'documents.upload': 'all' });
    expect(canPerformAction('uploadDocument')).toBe(true);
  });
  it('assessments.view alone cannot create or edit a note', () => {
    setCaps({ 'assessments.view': 'all' });
    expect(canPerformAction('createAssessment')).toBe(false);
    expect(canPerformAction('editAssessment')).toBe(false);
    setCaps({ 'assessments.create': 'all' });
    expect(canPerformAction('createAssessment')).toBe(true);
    expect(canPerformAction('editAssessment')).toBe(false);
  });
});
