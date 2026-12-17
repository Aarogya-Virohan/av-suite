import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import LoginPage from '../../app/login/page';
import { AuthGuard } from '../../components/auth/AuthGuard';
import { TwoStepSetup } from './TwoStepPieces';
import { TwoStepCard } from './TwoStepCard';
import { cleanCode, groupKey, loginStepFromError, recoveryCodesText } from './two-step';

vi.mock('../../lib/api-client', () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
  apiErrorCode: (e: { apiErrorCode?: string } | null) => e?.apiErrorCode,
}));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }) }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('qrcode.react', () => ({ QRCodeSVG: (p: { value: string }) => <svg data-testid="qr" data-value={p.value} /> }));

const post = vi.mocked(apiClient.post);
const get = vi.mocked(apiClient.get);

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

function fakeJwt() {
  const payload = btoa(JSON.stringify({ sub: 'u1', clinic_id: 'c1', role: 'admin', exp: Math.floor(Date.now() / 1000) + 3600 }));
  return `h.${payload}.s`;
}

function apiError(detail: unknown, status = 400) {
  const d = detail as { code?: string; message?: string };
  return Object.assign(new Error(d.message ?? 'x'), { apiErrorCode: d.code, response: { status, data: { detail } } });
}

const STATUS = {
  on: false, on_since: null, recovery_codes_low: false, available: true, setup_required: false, reminder: false,
};

beforeEach(() => {
  useAuthStore.setState({ email: 'asha@clinic.in', mustChangePassword: false, twoStepSetupRequired: false });
  get.mockImplementation(async (url: string) => {
    if (url === '/two-step') return { data: { data: STATUS } };
    if (url === '/auth/me') return { data: { data: { user: { id: 'u1', role: 'admin' } } } };
    return { data: { data: [] } };
  });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  post.mockReset();
  window.localStorage.clear();
});

const BANNED = /\b(mfa|totp|denied|expired|warning|danger|risky|fatal)\b/i;

describe('helpers', () => {
  it('reads the challenge, cleans codes and groups the key', () => {
    expect(loginStepFromError(apiError({ code: 'TWO_STEP_CODE_REQUIRED', challenge_token: 't' }))).toEqual({
      code: 'TWO_STEP_CODE_REQUIRED', challenge: 't',
    });
    expect(loginStepFromError(apiError({ code: 'X' }))).toBeNull();
    expect(cleanCode('12 34-567')).toBe('123456');
    expect(groupKey('ABCDEFGHIJ')).toBe('ABCD EFGH IJ');
    expect(recoveryCodesText(['AAAAA-BBBBB'], 'a@b.in')).toContain('AAAAA-BBBBB');
  });
});

async function passwordStep() {
  wrap(<LoginPage />);
  fireEvent.change(await screen.findByLabelText('Email Address'), { target: { value: 'asha@clinic.in' } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-password' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

describe('login with two-step sign-in', () => {
  it('asks for the code after the password and signs in with it', async () => {
    post
      .mockRejectedValueOnce(apiError({ code: 'TWO_STEP_CODE_REQUIRED', message: 'm', challenge_token: 'chal' }))
      .mockResolvedValueOnce({ data: { data: { access_token: fakeJwt(), must_change_password: false } } });
    await passwordStep();
    const step = await screen.findByTestId('login-code-step');
    expect(step.textContent).not.toMatch(BANNED);
    const continueButton = screen.getByRole('button', { name: 'Continue' }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '12 3' } });
    expect(continueButton.disabled).toBe(true); // partial code
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '123 456' } });
    fireEvent.click(continueButton);
    await waitFor(() => expect(post).toHaveBeenLastCalledWith('/auth/login/code', { challenge_token: 'chal', code: '123456', remember: false }));
  });

  it('shows the calm message on a wrong code and lets the person retry', async () => {
    post
      .mockRejectedValueOnce(apiError({ code: 'TWO_STEP_CODE_REQUIRED', message: 'm', challenge_token: 'chal' }))
      .mockRejectedValueOnce(apiError({ code: 'TWO_STEP_CODE_INCORRECT', message: 'That code did not work. Please check it and try again.' }));
    await passwordStep();
    await screen.findByTestId('login-code-step');
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '000000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'That code did not work. Please check it and try again.');
    expect(screen.getByTestId('login-code-step')).toBeTruthy();
  });

  it('takes a recovery code', async () => {
    post
      .mockRejectedValueOnce(apiError({ code: 'TWO_STEP_CODE_REQUIRED', message: 'm', challenge_token: 'chal' }))
      .mockResolvedValueOnce({ data: { data: { access_token: fakeJwt() } } });
    await passwordStep();
    await screen.findByTestId('login-code-step');
    fireEvent.click(screen.getByRole('button', { name: 'Use a recovery code' }));
    fireEvent.change(screen.getByLabelText('Recovery code'), { target: { value: 'abcde-fghjk' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await waitFor(() =>
      expect(post).toHaveBeenLastCalledWith('/auth/login/code', { challenge_token: 'chal', recovery_code: 'ABCDE-FGHJK' }),
    );
  });

  it('lists the clinics after the code and opens one without a second code', async () => {
    post
      .mockRejectedValueOnce(apiError({ code: 'TWO_STEP_CODE_REQUIRED', message: 'm', challenge_token: 'chal' }))
      .mockRejectedValueOnce(
        apiError({
          code: 'WORKSPACE_SELECTION_REQUIRED', message: 'Select a workspace to continue.', challenge_token: 'done',
          workspaces: [
            { clinic_id: 'c1', name: 'North Clinic', role: 'admin' },
            { clinic_id: 'c2', name: 'South Clinic', role: 'therapist' },
          ],
        }),
      )
      .mockResolvedValueOnce({ data: { data: { access_token: fakeJwt() } } });
    await passwordStep();
    await screen.findByTestId('login-code-step');
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    fireEvent.click(await screen.findByText('South Clinic'));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith('/auth/login/code', { challenge_token: 'done', clinic_id: 'c2' }));
  });

  it('sends the person back to the password when the sign-in step has run out', async () => {
    post
      .mockRejectedValueOnce(apiError({ code: 'TWO_STEP_CODE_REQUIRED', message: 'm', challenge_token: 'chal' }))
      .mockRejectedValueOnce(apiError({ code: 'SIGN_IN_AGAIN', message: 'Please sign in again.' }, 401));
    await passwordStep();
    await screen.findByTestId('login-code-step');
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeTruthy();
  });

  it('a normal login without two-step is unchanged', async () => {
    post.mockResolvedValueOnce({ data: { data: { access_token: fakeJwt(), must_change_password: false } } });
    await passwordStep();
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('login-code-step')).toBeNull();
  });
});

describe('setup', () => {
  it('password, picture and key, first code, then recovery codes with a tick', async () => {
    const onDone = vi.fn();
    post.mockImplementation(async (url: string) => {
      if (url === '/two-step/setup') return { data: { data: { key: 'ABCDEFGHIJKLMNOP', qr_text: 'otpauth://totp/x', account: 'a' } } };
      if (url === '/two-step/enable')
        return { data: { data: { access_token: fakeJwt(), recovery_codes: Array.from({ length: 8 }, (_, i) => `AAAA${i}-BBBBB`) } } };
      throw new Error('unexpected');
    });
    wrap(<TwoStepSetup onDone={onDone} />);
    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect((await screen.findByTestId('qr')).getAttribute('data-value')).toBe('otpauth://totp/x');
    expect(screen.getByTestId('two-step-key').textContent).toBe('ABCD EFGH IJKL MNOP');
    fireEvent.change(screen.getByLabelText('Code from the app'), { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Turn on' }));
    const codes = await screen.findByTestId('recovery-codes');
    expect(codes.textContent).toContain('AAAA7-BBBBB');
    const done = screen.getByRole('button', { name: 'Done' }) as HTMLButtonElement;
    expect(done.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText('I have saved these codes'));
    fireEvent.click(done);
    expect(onDone).toHaveBeenCalled();
    expect(useAuthStore.getState().token).toBeTruthy();
  });

  it('My account: On badge, recovery codes and phone rows, no turn off and no number', async () => {
    get.mockResolvedValue({ data: { data: { ...STATUS, on: true, on_since: '2026-12-17T05:00:00Z' } } });
    wrap(<TwoStepCard />);
    const card = await screen.findByTestId('two-step-card');
    await screen.findByRole('button', { name: 'Get new codes' });
    expect(card.textContent).toContain('On');
    expect(card.textContent).toContain('Use one if you do not have your phone.');
    expect(screen.getByRole('button', { name: 'Set up on a new phone' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /turn off/i })).toBeNull();
    expect(screen.queryByTestId('codes-low')).toBeNull();
    expect(card.textContent).not.toMatch(/\d+ (recovery )?codes? left/i);
    expect(card.textContent).not.toMatch(BANNED);
  });

  it('My account: low recovery codes line only when the server says so', async () => {
    get.mockResolvedValue({ data: { data: { ...STATUS, on: true, recovery_codes_low: true } } });
    wrap(<TwoStepCard />);
    expect((await screen.findByTestId('codes-low')).textContent).toBe('You are running low on recovery codes. Get a new set.');
  });

  it('new phone: confirm, scan, first code, then new recovery codes', async () => {
    get.mockResolvedValue({ data: { data: { ...STATUS, on: true } } });
    post.mockImplementation(async (url: string) => {
      if (url === '/two-step/new-phone/start')
        return { data: { data: { key: 'NEWKEYNEWKEYNEWK', qr_text: 'otpauth://totp/new', setup_token: 'setup-tok' } } };
      if (url === '/two-step/new-phone/finish')
        return { data: { data: { access_token: fakeJwt(), recovery_codes: ['CCCCC-DDDDD'] } } };
      throw new Error('unexpected');
    });
    wrap(<TwoStepCard />);
    fireEvent.click(await screen.findByRole('button', { name: 'Set up on a new phone' }));
    fireEvent.change(screen.getByLabelText('Your password'), { target: { value: 'pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Use a recovery code' }));
    fireEvent.change(screen.getByLabelText('Recovery code'), { target: { value: 'aaaaa-bbbbb' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith('/two-step/new-phone/start', { password: 'pw', recovery_code: 'AAAAA-BBBBB' }),
    );
    expect((await screen.findByTestId('qr')).getAttribute('data-value')).toBe('otpauth://totp/new');
    expect(screen.getByTestId('new-phone-scan').textContent).toContain('Your current phone keeps working until this code is accepted.');
    fireEvent.change(screen.getByLabelText('Code from the new phone'), { target: { value: '654321' } });
    fireEvent.click(screen.getByRole('button', { name: 'Use this phone' }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith('/two-step/new-phone/finish', { setup_token: 'setup-tok', code: '654321' }),
    );
    expect((await screen.findByTestId('recovery-codes')).textContent).toContain('CCCCC-DDDDD');
  });
});

describe('forced setup', () => {
  it('AuthGuard shows only the setup screen while the clinic asks for it', async () => {
    window.localStorage.setItem('token', fakeJwt());
    window.localStorage.setItem('access_token', fakeJwt());
    get.mockImplementation(async (url: string) => {
      if (url === '/two-step') return { data: { data: { ...STATUS, setup_required: true } } };
      return { data: { data: { user: { id: 'u1', role: 'front_desk' } } } };
    });
    wrap(
      <AuthGuard>
        <p>dashboard</p>
      </AuthGuard>,
    );
    expect(await screen.findByTestId('force-two-step-setup')).toBeTruthy();
    expect(screen.queryByText('dashboard')).toBeNull();
  });
});
