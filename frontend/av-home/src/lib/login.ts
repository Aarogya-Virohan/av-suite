import { apiFetch } from './api';
import { saveSession } from './session';

/** Same call as the CRM login (frontend/crm/src/app/login/page.tsx). */
export async function signIn(email: string, password: string, clinicId?: string): Promise<void> {
  const res = await apiFetch<{ access_token?: string; data?: { access_token?: string } }>('/auth/login', {
    method: 'POST',
    auth: false,
    body: { email: email.trim(), password, ...(clinicId ? { clinic_id: clinicId } : {}) },
  });
  const token = res?.access_token || res?.data?.access_token;
  if (!token) throw new Error('Could not sign in. Please try again.');
  saveSession(token, email.trim());
}

export function validEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}
