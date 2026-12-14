import { describe, expect, it } from 'vitest';
import { requestAccessLink, requestAccessText } from './support';
import { toApiError } from './api';
import { toolUrl } from './hub';
import { tokenExpired } from './session';

describe('requestAccessLink', () => {
  it('builds a wa.me link with the message filled in', () => {
    const link = requestAccessLink('Posture Tool', 'Clinic 2', '+91 98765 43210');
    expect(link).toBe(`https://wa.me/919876543210?text=${encodeURIComponent(requestAccessText('Posture Tool', 'Clinic 2'))}`);
  });

  it('returns null without a support number', () => {
    expect(requestAccessLink('Posture Tool', 'Clinic 2', '')).toBeNull();
    expect(requestAccessLink('Posture Tool', 'Clinic 2', '12')).toBeNull();
  });
});

describe('toApiError', () => {
  it('reads the workspace choice from a login error', () => {
    const e = toApiError(400, { detail: { code: 'WORKSPACE_SELECTION_REQUIRED', message: 'Choose', workspaces: [{ clinic_id: 'a', name: 'A', role: 'admin' }, { bad: 1 }] } });
    expect(e.code).toBe('WORKSPACE_SELECTION_REQUIRED');
    expect(e.workspaces).toHaveLength(1);
  });

  it('never shows a raw capability key on a plain 403', () => {
    expect(toApiError(403, { detail: 'Missing required capability: x.y' }).message).not.toContain('capability');
  });

  it('reads the envelope code', () => {
    expect(toApiError(403, { data: null, meta: { error: { code: 'WORKSPACE_SUSPENDED', message: 'Paused' } } }).code).toBe('WORKSPACE_SUSPENDED');
  });

  it('hides server error text', () => {
    expect(toApiError(500, { detail: 'Traceback' }).message).toBe('Something did not work. Please try again.');
  });
});

describe('toolUrl', () => {
  it('uses hub paths in hub mode', () => {
    expect(toolUrl('posture', true, { crm: undefined, posture: undefined, exercises: undefined, screening: undefined })).toBe('/posture');
  });
  it('uses the tool URL outside the hub, or null', () => {
    const urls = { crm: 'https://crm.example.in/', posture: undefined, exercises: undefined, screening: undefined };
    expect(toolUrl('crm', false, urls)).toBe('https://crm.example.in');
    expect(toolUrl('posture', false, urls)).toBeNull();
  });
});

describe('tokenExpired', () => {
  const tok = (exp: number) => `x.${btoa(JSON.stringify({ exp }))}.y`;
  it('checks exp', () => {
    expect(tokenExpired(tok(200), 100)).toBe(false);
    expect(tokenExpired(tok(50), 100)).toBe(true);
    expect(tokenExpired('garbage', 100)).toBe(true);
    expect(tokenExpired(null, 100)).toBe(true);
  });
});
