import { afterEach, describe, expect, it } from 'vitest';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { apiClient, apiErrorCode } from './api-client';

const originalAdapter = apiClient.defaults.adapter;

/** Makes the next request fail with the given status and body. */
function failWith(status: number, data: unknown) {
  apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    throw new AxiosError(`Request failed with status code ${status}`, 'ERR_BAD_REQUEST', config, null, {
      status,
      statusText: '',
      headers: new AxiosHeaders(),
      config,
      data,
    });
  };
}

afterEach(() => {
  apiClient.defaults.adapter = originalAdapter;
});

describe('api-client error messages', () => {
  it('reads message and code from a structured detail object', async () => {
    failWith(400, {
      detail: { code: 'WORKSPACE_SELECTION_REQUIRED', message: 'Select a workspace to continue.', workspaces: [] },
    });
    const err = await apiClient.post('/auth/login', {}).catch((e) => e);
    expect(err.message).toBe('Select a workspace to continue.');
    expect(apiErrorCode(err)).toBe('WORKSPACE_SELECTION_REQUIRED');
  });

  it('still reads a plain string detail', async () => {
    failWith(409, { detail: 'Email already registered' });
    const err = await apiClient.post('/users', {}).catch((e) => e);
    expect(err.message).toBe('Email already registered');
  });

  it('still joins a validation array', async () => {
    failWith(422, { detail: [{ msg: "Input should be 'active', 'inactive' or 'discharged'" }] });
    const err = await apiClient.get('/patients').catch((e) => e);
    expect(err.message).toBe("Input should be 'active', 'inactive' or 'discharged'");
  });
});

describe('403 messages (#9)', () => {
  it('a 403 without a code never shows the raw capability key', async () => {
    failWith(403, { detail: 'Missing required capability: documents.upload' });
    const err = await apiClient.post('/documents', {}).catch((e) => e);
    expect(err.message).toBe("You don't have access to this. Ask your admin.");
  });

  it('a 403 with a known code keeps its own message', async () => {
    failWith(403, { detail: { code: 'PRODUCT_NOT_ENTITLED', message: 'This clinic does not have that tool.' } });
    const err = await apiClient.get('/prescriptions').catch((e) => e);
    expect(err.message).toBe('This clinic does not have that tool.');
  });

  it('other statuses are not touched', async () => {
    failWith(404, { detail: 'Patient not found' });
    const err = await apiClient.get('/patients/x').catch((e) => e);
    expect(err.message).toBe('Patient not found');
  });
});

describe('temporary password (D-045)', () => {
  it('403 PASSWORD_CHANGE_REQUIRED keeps the session and switches the forced screen on', async () => {
    const { useAuthStore } = await import('../store');
    window.localStorage.setItem('token', 'keep-me');
    useAuthStore.getState().setMustChangePassword(false);
    failWith(403, { detail: { code: 'PASSWORD_CHANGE_REQUIRED', message: 'Change your temporary password first.' } });
    const err = await apiClient.get('/patients').catch((e) => e);
    expect(apiErrorCode(err)).toBe('PASSWORD_CHANGE_REQUIRED');
    expect(useAuthStore.getState().mustChangePassword).toBe(true);
    expect(window.localStorage.getItem('token')).toBe('keep-me');
    useAuthStore.getState().setMustChangePassword(false);
    window.localStorage.removeItem('token');
  });

  it('reads the code from the envelope shape too', async () => {
    const { useAuthStore } = await import('../store');
    useAuthStore.getState().setMustChangePassword(false);
    failWith(403, { data: null, meta: { error: { code: 'PASSWORD_CHANGE_REQUIRED', message: 'Change it.' } } });
    await apiClient.get('/appointments').catch(() => null);
    expect(useAuthStore.getState().mustChangePassword).toBe(true);
    useAuthStore.getState().setMustChangePassword(false);
  });

  it('a 401 from change-password (wrong current password) does not sign the user out', async () => {
    window.localStorage.setItem('token', 'keep-me');
    failWith(401, { detail: 'Current password is incorrect' });
    const err = await apiClient.post('/auth/change-password', {}).catch((e) => e);
    expect(err.message).toBe('Current password is incorrect');
    expect(window.localStorage.getItem('token')).toBe('keep-me');
    window.localStorage.removeItem('token');
  });
});

describe('UI copy rule: no status codes in messages', () => {
  it('a failure with no message from the server gets a calm sentence, not "status code 500"', async () => {
    failWith(500, 'Internal Server Error');
    const err = await apiClient.get('/patients').catch((e) => e);
    expect(err.message).toBe('Something went wrong. Please try again.');
  });

  it('no answer from the server (network) gets a calm sentence too', async () => {
    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      throw new AxiosError('Network Error', 'ERR_NETWORK', config);
    };
    const err = await apiClient.get('/patients').catch((e) => e);
    expect(err.message).toBe('Could not reach AV Suite. Please check your internet connection and try again.');
  });
});
