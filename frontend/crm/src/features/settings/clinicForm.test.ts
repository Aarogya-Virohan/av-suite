import { describe, expect, it } from 'vitest';
import type { ClinicSettings } from './api';
import { afterSave, changedFields, formFrom } from './clinicForm';
import { settingsHeading } from './pageLayout';

const stored: ClinicSettings = {
  id: 'c1', name: 'Demo', code: 'ADP', branding_logo_url: null, branding_color: '#0D9488', logo_bg_mode: 'as_is',
  plan_tier: 'free', is_partner_clinic: false, created_at: '', updated_at: '2026-12-30T04:00:00.123456Z',
  city: 'Pune', phone: '+919811111111', gstin: null, pincode: '12', email: '',
};

describe('clinic settings form (BT-B7)', () => {
  it('sends nothing when nothing was touched, also with odd old values', () => {
    expect(changedFields(formFrom(stored), stored)).toEqual({});
  });

  it('sends only what was changed, in the stored format', () => {
    const form = formFrom(stored);
    form.profile = { ...form.profile, city: ' Pune ', phone: '98222 22222', gstin: '27aapfu0939f1zv', state: '  ' };
    expect(changedFields(form, stored)).toEqual({ phone: '+919822222222', gstin: '27AAPFU0939F1ZV' });
    form.profile.city = '';
    form.color = null;
    form.mode = 'white';
    expect(changedFields(form, stored)).toMatchObject({ city: null, branding_color: null, logo_bg_mode: 'white' });
  });

  it('keeps what was typed while the save was running', () => {
    const sent = formFrom(stored);
    sent.profile = { ...sent.profile, city: 'Goa' };
    const now = { ...sent, profile: { ...sent.profile, state: 'typed later' } };
    const saved = { ...stored, city: 'Goa', website: 'www.x.in' };
    const next = afterSave(now, sent, saved);
    expect(next.profile).toMatchObject({ city: 'Goa', state: 'typed later', website: 'www.x.in' });
    expect(changedFields(next, saved)).toEqual({ state: 'typed later' });
  });
});

describe('settings heading (CRM-18)', () => {
  it('names only what the person has', () => {
    expect(settingsHeading(['account'])).toEqual({ title: 'My account', subtitle: 'Your password and sign-in' });
    expect(settingsHeading(['fees', 'account'])).toEqual({ title: 'Clinic Settings', subtitle: 'Fee list and your account' });
    expect(settingsHeading(['clinic', 'fees', 'users', 'audit', 'account']).subtitle).toBe(
      'Clinic branding, fee list, users, audit log and your account',
    );
  });
});
