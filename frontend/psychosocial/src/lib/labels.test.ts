import { describe, expect, it } from 'vitest';
import { roleLabel } from './roles';
import { TOOL_NAMES, tabTitle } from './tool-names';

describe('roleLabel', () => {
  it('matches the CRM wording', () => {
    expect(roleLabel('front_desk')).toBe('Front Desk');
    expect(roleLabel('therapist')).toBe('Therapist');
    expect(roleLabel('admin')).toBe('Admin');
    expect(roleLabel('clinic_owner')).toBe('Clinic Owner');
    expect(roleLabel(null)).toBe('Member');
  });
});

describe('tool names', () => {
  it('are the three decided names, without "AI"', () => {
    expect(Object.values(TOOL_NAMES)).toEqual(['Exercise Library', 'Posture Analysis', 'Psychosocial Screening']);
    expect(Object.values(TOOL_NAMES).some((n) => /\bAI\b/.test(n))).toBe(false);
  });

  it('builds the tab title', () => {
    expect(tabTitle(TOOL_NAMES.posture)).toBe('Posture Analysis · AV Suite');
  });
});
