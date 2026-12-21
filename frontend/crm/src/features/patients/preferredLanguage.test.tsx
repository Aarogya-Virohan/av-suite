import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { testing } from '../../lib/i18n/runtime';
import { toPatientPayload } from '../../lib/schemas';
import type { Patient } from '../../types/api';
import { AddPatientSlideOver } from './components/AddPatientSlideOver';
import { EditPatientSlideOver } from './components/EditPatientSlideOver';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn() }, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

const post = vi.mocked(apiClient.post);
const patch = vi.mocked(apiClient.patch);
const original = useAuthStore.getState();

const REGISTRY = [
  { code: 'en', name: 'English', english_name: 'English', direction: 'ltr', date_locale: 'en-IN', live: true },
  { code: 'hi', name: 'हिन्दी', english_name: 'Hindi', direction: 'ltr', date_locale: 'hi-IN', live: true },
  { code: 'ta', name: 'தமிழ்', english_name: 'Tamil', direction: 'ltr', date_locale: 'ta-IN', live: true },
] as const;

const wrap = (node: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>{node}</QueryClientProvider>);

const patient = (extra: Partial<Patient> = {}) =>
  ({
    id: 'p1', clinic_id: 'c1', display_number: 7, first_name: 'Asha', last_name: 'Verma', age: 41, date_of_birth: null,
    phone: '+919876501234', gender: 'female', chief_complaint: 'Knee pain', referral_source: null, status: 'active',
    preferred_language: null, user_id: null, created_at: '', updated_at: '', ...extra,
  }) as unknown as Patient;

const type = (id: string, value: string) => fireEvent.change(document.getElementById(id)!, { target: { value } });

beforeEach(() => {
  testing.reset();
  testing.setRegistry(REGISTRY as never);
  useAuthStore.setState({ role: 'admin' as never, capabilities: {} as never });
  post.mockResolvedValue({ data: { data: { id: 'p9' } } } as never);
  patch.mockResolvedValue({ data: { data: { id: 'p1' } } } as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useAuthStore.setState({ role: original.role, capabilities: original.capabilities });
});

function optionsOf(select: HTMLElement) {
  return within(select).getAllByRole('option').map((o) => [(o as HTMLOptionElement).value, o.textContent]);
}

describe('Add Patient: preferred language', () => {
  it('lists Not set first, then the offered languages by their English name', () => {
    wrap(<AddPatientSlideOver isOpen onClose={() => {}} />);
    const select = screen.getByLabelText('Preferred language') as HTMLSelectElement;
    expect(select.value).toBe('');
    expect(optionsOf(select)).toEqual([['', 'Not set (English)'], ['en', 'English'], ['hi', 'Hindi'], ['ta', 'Tamil']]);
    // it sits in the Demographics section, before Contact & Source
    const heads = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent);
    expect(heads.slice(0, 2)).toEqual(['Demographics', 'Contact & Source']);
    expect(document.getElementById('add-patient-language')!.compareDocumentPosition(screen.getByText('Contact & Source')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  async function save(language?: string) {
    wrap(<AddPatientSlideOver isOpen onClose={() => {}} />);
    type('add-patient-first', 'Asha');
    type('add-patient-last', 'Verma');
    type('add-patient-age', '41');
    type('add-patient-phone', '9876501234');
    type('add-patient-complaint', 'Knee pain');
    if (language) fireEvent.change(screen.getByLabelText('Preferred language'), { target: { value: language } });
    fireEvent.click(screen.getByRole('button', { name: /save patient/i }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    return post.mock.calls[0][1] as Record<string, unknown>;
  }

  it('sends the chosen language', async () => {
    expect(await save('hi')).toMatchObject({ preferred_language: 'hi' });
  });

  it('sends null when it is left as Not set', async () => {
    expect(await save()).toMatchObject({ preferred_language: null });
  });
});

describe('Edit Patient: preferred language', () => {
  it('shows the saved language and offers the same list', () => {
    wrap(<EditPatientSlideOver isOpen onClose={() => {}} patient={patient({ preferred_language: 'ta' })} />);
    const select = screen.getByLabelText('Preferred language') as HTMLSelectElement;
    expect(select.value).toBe('ta');
    expect(optionsOf(select)).toEqual([['', 'Not set (English)'], ['en', 'English'], ['hi', 'Hindi'], ['ta', 'Tamil']]);
  });

  it('shows Not set for a patient without a language', () => {
    wrap(<EditPatientSlideOver isOpen onClose={() => {}} patient={patient()} />);
    expect((screen.getByLabelText('Preferred language') as HTMLSelectElement).value).toBe('');
  });

  it('sends the new language, and null when it is cleared', async () => {
    wrap(<EditPatientSlideOver isOpen onClose={() => {}} patient={patient({ preferred_language: 'ta' })} />);
    fireEvent.change(screen.getByLabelText('Preferred language'), { target: { value: 'hi' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    expect(patch.mock.calls[0][1]).toMatchObject({ preferred_language: 'hi' });

    fireEvent.change(screen.getByLabelText('Preferred language'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(2));
    expect(patch.mock.calls[1][1]).toMatchObject({ preferred_language: null });
  });

  it('does not send the language when it was not changed', async () => {
    wrap(<EditPatientSlideOver isOpen onClose={() => {}} patient={patient({ preferred_language: 'ta' })} />);
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    expect(patch.mock.calls[0][1]).not.toHaveProperty('preferred_language');
  });

  it('keeps a saved language that is not offered right now', () => {
    wrap(<EditPatientSlideOver isOpen onClose={() => {}} patient={patient({ preferred_language: 'fr' })} />);
    const select = screen.getByLabelText('Preferred language') as HTMLSelectElement;
    expect(select.value).toBe('fr');
  });
});

describe('payload', () => {
  it('blank language becomes null', () => {
    const base = { first_name: 'A', last_name: 'B', date_of_birth: '', age: '30', phone: '9876501234', gender: null, chief_complaint: 'x', referral_source: null, status: 'active' as const };
    expect(toPatientPayload({ ...base, preferred_language: '' }).preferred_language).toBeNull();
    expect(toPatientPayload({ ...base }).preferred_language).toBeNull();
    expect(toPatientPayload({ ...base, preferred_language: 'hi' }).preferred_language).toBe('hi');
  });
});
