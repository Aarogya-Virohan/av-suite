import { afterEach, describe, expect, it, vi } from 'vitest';

async function load(basePath = '/exercises') {
  vi.resetModules();
  vi.stubEnv('NEXT_PUBLIC_BASE_PATH', basePath);
  return import('./api-errors');
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('permissionSafeMessage', () => {
  it('never lets a raw capability key through on a 403', async () => {
    const { permissionSafeMessage, PERMISSION_DENIED_MESSAGE } = await load();
    expect(permissionSafeMessage(403, 'Missing required capability: documents.upload')).toBe(PERMISSION_DENIED_MESSAGE);
    expect(permissionSafeMessage(403, 'missing required capability: x.y')).toBe(PERMISSION_DENIED_MESSAGE);
  });

  it('leaves other messages alone', async () => {
    const { permissionSafeMessage } = await load();
    expect(permissionSafeMessage(403, 'Your clinic is paused.')).toBe('Your clinic is paused.');
    expect(permissionSafeMessage(400, 'Missing required capability: a.b')).toBe('Missing required capability: a.b');
    expect(permissionSafeMessage(403, undefined)).toBeUndefined();
  });
});

describe('handlePasswordChangeRequired', () => {
  it('sends a 403 PASSWORD_CHANGE_REQUIRED to the CRM', async () => {
    const assign = vi.fn();
    vi.stubGlobal('window', { location: { assign } });
    const { handlePasswordChangeRequired } = await load();
    expect(handlePasswordChangeRequired(403, 'PASSWORD_CHANGE_REQUIRED')).toBe(true);
    expect(assign).toHaveBeenCalledWith('/crm');
  });

  it('does nothing for other errors', async () => {
    const assign = vi.fn();
    vi.stubGlobal('window', { location: { assign } });
    const { handlePasswordChangeRequired } = await load();
    expect(handlePasswordChangeRequired(403, 'WORKSPACE_SUSPENDED')).toBe(false);
    expect(handlePasswordChangeRequired(401, 'PASSWORD_CHANGE_REQUIRED')).toBe(false);
    expect(assign).not.toHaveBeenCalled();
  });
});
