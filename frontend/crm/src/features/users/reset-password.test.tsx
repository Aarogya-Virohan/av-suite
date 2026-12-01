import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { ResetPasswordSlideOver } from './components/ResetPasswordSlideOver';

vi.mock('../../lib/api-client', () => ({ apiClient: { post: vi.fn() }, apiErrorCode: vi.fn() }));
const toastCalls = vi.fn();
vi.mock('sonner', () => ({ toast: { success: (...a: unknown[]) => toastCalls(a), error: (...a: unknown[]) => toastCalls(a), info: vi.fn() } }));

const post = vi.mocked(apiClient.post);
const staff = { id: 'u 7', first_name: 'Ravi', last_name: 'Nair', email: 'ravi@clinic.in', role: 'therapist', is_active: true } as never;

function Harness() {
  const [user, setUser] = React.useState<typeof staff | null>(staff);
  return <ResetPasswordSlideOver user={user} onClose={() => setUser(null)} />;
}

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { qc, ...render(<QueryClientProvider client={qc}><Harness /></QueryClientProvider>) };
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('Team > reset staff password (D-045)', () => {
  it('posts to the staff reset route, shows the password once, and drops it on "I have saved it"', async () => {
    post.mockResolvedValue({ data: { data: { temp_password: 'Qx7-Temp-9921' } } } as never);
    const { qc } = renderPanel();
    fireEvent.click(screen.getByRole('button', { name: 'Make new password' }));
    const value = await screen.findByTestId('temp-password-value');
    expect(value.textContent).toBe('Qx7-Temp-9921');
    expect(post).toHaveBeenCalledWith('/users/u%207/reset-password');
    // Not in any toast, not in the query cache.
    expect(JSON.stringify(toastCalls.mock.calls)).not.toContain('Qx7-Temp-9921');
    expect(JSON.stringify(qc.getMutationCache().getAll().map((m) => m.state.data ?? null))).not.toContain('Qx7-Temp-9921');
    // Escape does not close it.
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByTestId('temp-password-modal')).not.toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'I have saved it' }));
    await waitFor(() => expect(screen.queryByTestId('temp-password-modal')).toBeNull());
    expect(document.body.textContent).not.toContain('Qx7-Temp-9921');
  });

  it('accepts the bare contract answer', async () => {
    post.mockResolvedValue({ data: { temp_password: 'Bare-Pass-5521' } } as never);
    renderPanel();
    fireEvent.click(screen.getByRole('button', { name: 'Make new password' }));
    expect((await screen.findByTestId('temp-password-value')).textContent).toBe('Bare-Pass-5521');
  });

  it('shows a refusal in the panel and no password', async () => {
    post.mockRejectedValue(Object.assign(new Error('Only a clinic admin can reset passwords.'), { response: { status: 403 } }));
    renderPanel();
    fireEvent.click(screen.getByRole('button', { name: 'Make new password' }));
    expect((await screen.findByTestId('reset-password-error')).textContent).toBe('Only a clinic admin can reset passwords.');
    expect(screen.queryByTestId('temp-password-modal')).toBeNull();
  });
});
