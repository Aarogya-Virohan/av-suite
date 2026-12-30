import { normalizePhone } from '../../lib/phone';
import { CLINIC_PROFILE_KEYS, type ClinicProfile, type ClinicSettings, type ClinicSettingsUpdate, type LogoBgMode } from './api';
import { EMPTY_PROFILE, type ProfileForm } from './profile';

/** What a person can change on Settings > Clinic & Branding. */
export interface ClinicForm {
  /** null = no clinic colour, the AV Suite theme applies. */
  color: string | null;
  logo: string | null;
  mode: LogoBgMode;
  profile: ProfileForm;
}

export function formFrom(settings: ClinicSettings): ClinicForm {
  const profile = { ...EMPTY_PROFILE };
  for (const key of CLINIC_PROFILE_KEYS) profile[key] = settings[key] ?? '';
  return {
    color: settings.branding_color ?? null,
    logo: settings.branding_logo_url ?? null,
    mode: settings.logo_bg_mode ?? 'as_is',
    profile,
  };
}

/** Empty fields are saved as empty (null), GSTIN in capitals, the phone as +91... */
function toSave(key: keyof ClinicProfile, raw: string): string | null {
  const value = raw.trim();
  if (!value) return null;
  if (key === 'gstin') return value.toUpperCase();
  if (key === 'phone') return normalizePhone(value) ?? value;
  return value;
}

/**
 * Only the fields that differ from the settings the form was opened with
 * (BT-B7: a second tab must not put old values back).
 */
export function changedFields(form: ClinicForm, opened: ClinicSettings): ClinicSettingsUpdate {
  const before = formFrom(opened);
  const out: ClinicSettingsUpdate = {};
  for (const key of CLINIC_PROFILE_KEYS) {
    if (form.profile[key] === before.profile[key]) continue;
    const value = toSave(key, form.profile[key]);
    if (value !== (opened[key] || null)) out[key] = value;
  }
  if (form.color !== before.color) out.branding_color = form.color;
  // The logo is checked and resized on upload, so an unchanged one is not sent again.
  if (form.logo !== before.logo) out.branding_logo_url = form.logo;
  if (form.mode !== before.mode) out.logo_bg_mode = form.mode;
  return out;
}

/** The form after a save: the saved values, but what was typed while saving stays. */
export function afterSave(now: ClinicForm, sent: ClinicForm, saved: ClinicSettings): ClinicForm {
  const next = formFrom(saved);
  for (const key of CLINIC_PROFILE_KEYS) {
    if (now.profile[key] !== sent.profile[key]) next.profile[key] = now.profile[key];
  }
  if (now.color !== sent.color) next.color = now.color;
  if (now.logo !== sent.logo) next.logo = now.logo;
  if (now.mode !== sent.mode) next.mode = now.mode;
  return next;
}
