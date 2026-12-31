import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../../lib/api-client';
import { useAuthStore } from '../../../store';
import { useUnsavedNotes } from '../../assessments/unsavedNotes';
import { SoapNotesTab } from './SoapNotesTab';

vi.mock('../../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  apiErrorCode: (e: { apiErrorCode?: string }) => e?.apiErrorCode,
  API_BASE_URL: '',
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

const get = vi.mocked(apiClient.get);
const post = vi.mocked(apiClient.post);
const patch = vi.mocked(apiClient.patch);

const note = (over: Record<string, unknown> = {}) => ({
  id: 'n1', patient_id: 'p1', clinic_id: 'c1', therapist_id: 'me', specialty: 'physiotherapy', diagnosis: 'LBP',
  is_reassessment: false, finalized: false, form_data: { subjective: 'stored', old_key: 'kept' },
  created_at: '2026-12-30T05:00:00Z', updated_at: 'v1', author_name: 'Dr. Asha Rao', author_works_here: true, finished_by_name: null, ...over,
});
let stored: ReturnType<typeof note>[] = [];
let client: QueryClient;

const show = (patientId = 'p1') => {
  const view = render(<QueryClientProvider client={client}><SoapNotesTab patientId={patientId} /></QueryClientProvider>);
  return view;
};
const field = (label: RegExp) => screen.getByLabelText(label) as HTMLTextAreaElement;
const type = (label: RegExp, value: string) => fireEvent.change(field(label), { target: { value } });
const button = (name: string) => screen.queryAllByRole('button', { name })[0] as HTMLButtonElement | undefined;
const leaves = () => {
  const event = new Event('beforeunload', { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
};
const signIn = (userId: string, role = 'therapist') =>
  act(() => useAuthStore.setState({
    userId, clinicId: 'c1', role: role as never,
    capabilities: { 'assessments.view': 'all', 'assessments.create': 'all', 'assessments.edit': 'all' },
  }));

beforeEach(() => {
  stored = [];
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 300_000 } } });
  get.mockImplementation(async () => ({ data: { items: stored, total: stored.length } }) as never);
  signIn('me');
  useUnsavedNotes.setState({ notes: {}, saving: {}, created: {} });
  vi.spyOn(window, 'confirm').mockReturnValue(true);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('unsaved text (LIVE-B2)', () => {
  it('comes back after another tab was open, with a line and a Discard button that asks first', async () => {
    const view = show();
    await screen.findByLabelText(/Subjective/);
    expect(leaves()).toBe(false);
    type(/Subjective/, 'twenty minutes');
    view.unmount();
    expect(leaves()).toBe(true); // also on every other page of the CRM
    show();
    expect((await screen.findByText('Unsaved text restored')).textContent).toBeTruthy();
    expect(field(/Subjective/).value).toBe('twenty minutes');
    expect(localStorage.length + sessionStorage.length).toBe(0);

    fireEvent.click(button('Discard')!);
    const keep = screen.getByRole('button', { name: 'Keep my text' });
    expect(document.activeElement).toBe(keep);
    fireEvent.click(keep);
    expect(field(/Subjective/).value).toBe('twenty minutes');
    fireEvent.click(button('Discard')!);
    fireEvent.click(screen.getAllByRole('button', { name: 'Discard' }).at(-1)!);
    expect(field(/Subjective/).value).toBe('');
    expect(leaves()).toBe(false);
  });

  it('is kept for each note and patient, and only for the same person', async () => {
    stored = [note(), note({ id: 'n2', created_at: '2026-12-01T05:00:00Z', diagnosis: 'Knee' })];
    const view = show();
    await screen.findByText('Knee');
    type(/Subjective/, 'text of n1');
    fireEvent.click(screen.getByText('Knee'));
    expect(field(/Subjective/).value).toBe('stored');
    fireEvent.click(screen.getByText('LBP'));
    expect(field(/Subjective/).value).toBe('text of n1');
    view.unmount();

    // session ended, the same person comes back
    act(() => useAuthStore.setState({ userId: null, clinicId: null }));
    signIn('me');
    expect(Object.keys(useUnsavedNotes.getState().notes)).toHaveLength(1);
    act(() => useAuthStore.setState({ userId: null, clinicId: null }));
    signIn('somebody else');
    expect(Object.keys(useUnsavedNotes.getState().notes)).toHaveLength(0);
  });

  it('text typed while a draft is being saved is not lost', async () => {
    let answer: (v: unknown) => void = () => {};
    post.mockImplementation(() => new Promise((ok) => { answer = ok; }) as never);
    show();
    await screen.findByLabelText(/Subjective/);
    type(/Subjective/, 'one');
    fireEvent.click(button('Save draft')!);
    type(/Subjective/, 'one two');
    await waitFor(() => expect(post).toHaveBeenCalled());
    const saved = note({ id: 'new1', diagnosis: null, form_data: { subjective: 'one' } });
    stored = [saved];
    await act(async () => answer({ data: saved }));
    expect(field(/Subjective/).value).toBe('one two');
    patch.mockResolvedValue({ data: { ...saved, updated_at: 'v2', form_data: { subjective: 'one two' } } } as never);
    await waitFor(() => expect(button('Save draft')!.disabled).toBe(false));
    fireEvent.click(button('Save draft')!);
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1));
    expect(patch.mock.calls[0]).toEqual(['/assessments/new1', { form_data: expect.objectContaining({ subjective: 'one two' }), expected_updated_at: 'v1' }]);
    expect(post).toHaveBeenCalledTimes(1);
  });
});

describe('saving (BT-B6, BT-B7)', () => {
  it.each(['Save draft', 'Finalize & lock'])('%s clicked twice, and again from a reopened tab, creates one note', async (name) => {
    let answer: (v: unknown) => void = () => {};
    post.mockImplementation(() => new Promise((ok) => { answer = ok; }) as never);
    const view = show();
    await screen.findByLabelText(/Subjective/);
    type(/Subjective/, 'pain');
    const save = button(name)!;
    act(() => { save.click(); save.click(); });
    expect(button(name)!.disabled).toBe(true);
    view.unmount();
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'New note' }));
    for (const b of screen.getAllByRole('button', { name })) fireEvent.click(b);
    expect(post).toHaveBeenCalledTimes(1);
    const saved = note({ id: 'new1', finalized: name !== 'Save draft', form_data: { subjective: 'pain' } });
    stored = [saved];
    await act(async () => answer({ data: saved }));
    await waitFor(() => expect(screen.queryByText('New note (not saved yet)')).toBeNull());
    expect(field(/Subjective/).value).toBe('pain');
    expect(leaves()).toBe(false);
  });

  it('sends only what changed and the version it started from, and keeps unknown keys', async () => {
    stored = [note()];
    patch.mockResolvedValue({ data: note({ updated_at: 'v2' }) } as never);
    show();
    await screen.findByText('LBP');
    type(/Plan/, 'walk');
    fireEvent.click(button('Save draft')!);
    await waitFor(() => expect(patch).toHaveBeenCalled());
    expect(patch.mock.calls[0][1]).toEqual({
      form_data: { subjective: 'stored', old_key: 'kept', objective: '', assessment: '', plan: 'walk', area: null, pain_vas: null },
      expected_updated_at: 'v1',
    });
  });

  it('changed elsewhere: the text stays, saving stops, Reload asks first', async () => {
    stored = [note()];
    patch.mockImplementation(async () => {
      stored = [note({ updated_at: 'v2', form_data: { subjective: 'from the other tab' } })];
      throw Object.assign(new Error('Someone else changed this in the meantime.'), { apiErrorCode: 'CHANGED_ELSEWHERE' });
    });
    show();
    await screen.findByText('LBP');
    type(/Subjective/, 'mine');
    fireEvent.click(button('Save draft')!);
    await screen.findByText('Someone else changed this in the meantime. Reload to see the new version.');
    expect(field(/Subjective/).value).toBe('mine');
    expect(button('Save draft')!.disabled && button('Finalize & lock')!.disabled).toBe(true);
    fireEvent.click(button('Reload')!);
    fireEvent.click(screen.getByRole('button', { name: 'Load new version' }));
    await waitFor(() => expect(field(/Subjective/).value).toBe('from the other tab'));
  });

  it('any other error keeps the text and allows another try', async () => {
    post.mockRejectedValueOnce(new Error('Could not reach AV Suite.'));
    show();
    await screen.findByLabelText(/Subjective/);
    type(/Subjective/, 'mine');
    fireEvent.click(button('Finalize & lock')!);
    await waitFor(() => expect(button('Finalize & lock')!.disabled).toBe(false));
    expect(field(/Subjective/).value).toBe('mine');
  });
});

describe('author (LIVE-B8)', () => {
  it('another person reads a draft and sees who wrote it', async () => {
    stored = [note({ therapist_id: 'other' })];
    signIn('me', 'admin');
    show();
    await waitFor(() => expect(screen.getAllByText('Written by Dr. Asha Rao')).toHaveLength(2)); // list and note
    expect(field(/Subjective/).value).toBe('stored');
    expect(field(/Subjective/).disabled).toBe(true);
    expect(button('Save draft')).toBeUndefined();
    expect(button('Finalize & lock')).toBeUndefined();
  });

  it('the author left: an admin finishes it, a therapist does not', async () => {
    stored = [note({ therapist_id: 'gone', author_works_here: false })];
    const view = show();
    await screen.findByText('LBP');
    expect(button('Finalize & lock')).toBeUndefined();
    view.unmount();
    signIn('me', 'admin');
    show();
    await screen.findByText('LBP');
    expect(button('Save draft')).toBeUndefined();
    const done = note({ therapist_id: 'gone', author_works_here: false, finalized: true, updated_at: 'v2', finished_by_name: 'Neha Kapoor' });
    patch.mockImplementation(async () => { stored = [done]; return { data: done } as never; });
    fireEvent.click(button('Finalize & lock')!);
    expect(await screen.findAllByText('Written by Dr. Asha Rao, finished by Neha Kapoor')).toHaveLength(2);
    expect(patch.mock.calls[0][1]).toEqual({ finalized: true, expected_updated_at: 'v1' });
    expect(button('Finalize & lock')).toBeUndefined();
  });
});

describe('loading', () => {
  it('a failed load is not "No notes yet"', async () => {
    get.mockRejectedValueOnce(new Error('x'));
    show();
    expect(await screen.findByText('Could not load notes.')).toBeTruthy();
    expect(screen.queryByText('No notes yet.')).toBeNull();
    stored = [note()];
    fireEvent.click(button('Try again')!);
    expect(await screen.findByText('LBP')).toBeTruthy();
  });

  it('shows notes after the first page', async () => {
    const all = Array.from({ length: 520 }, (_, i) => note({ id: `n${i}`, diagnosis: `DX ${i}` }));
    get.mockImplementation(async (_url, config) => {
      const { offset, limit } = config!.params as { offset: number; limit: number };
      return { data: { items: all.slice(offset, offset + limit), total: all.length } } as never;
    });
    show();
    expect(await screen.findByText('DX 519')).toBeTruthy();
  });
});
