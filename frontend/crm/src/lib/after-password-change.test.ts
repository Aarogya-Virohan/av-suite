import { afterEach, describe, expect, it } from 'vitest';
import { afterLogin, rememberDestination, takeDestination } from './after-password-change';

const POSTURE = '/posture/analyze?patient_id=7&return=/crm/patients/7';

afterEach(() => window.sessionStorage.clear());

describe('afterLogin (Issue 5: a new staff member on a temporary password)', () => {
  it('a normal sign-in goes straight to the tool link, patient and return intact', () => {
    expect(afterLogin({ forced: false, hubMode: true, next: POSTURE })).toEqual({ goTo: POSTURE, remember: null });
  });

  it('a temporary password goes to the CRM first but keeps the tool link for afterwards', () => {
    expect(afterLogin({ forced: true, hubMode: true, next: POSTURE })).toEqual({ goTo: null, remember: POSTURE });
  });

  it('no next, or a next outside the hub, is dropped', () => {
    expect(afterLogin({ forced: true, hubMode: true, next: null })).toEqual({ goTo: null, remember: null });
    expect(afterLogin({ forced: false, hubMode: true, next: 'https://evil.example/x' })).toEqual({ goTo: null, remember: null });
    expect(afterLogin({ forced: false, hubMode: false, next: POSTURE })).toEqual({ goTo: null, remember: null });
  });
});

describe('the kept destination', () => {
  it('is returned once and then forgotten', () => {
    rememberDestination(POSTURE);
    expect(takeDestination()).toBe(POSTURE);
    expect(takeDestination()).toBeNull();
  });

  it('never returns something that is not a hub path', () => {
    window.sessionStorage.setItem('av.after-password-change', 'https://evil.example/x');
    expect(takeDestination()).toBeNull();
  });
});
