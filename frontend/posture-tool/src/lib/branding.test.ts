import { expect, it } from 'vitest';

import { initials } from './branding';

// LIVE-E6: the same initials as the CRM (components/ui/brand.tsx initialsOf).
it.each([
  ['Spine Care Clinic', 'SC'],
  ['ZZ Test Sunita Devi', 'ZD'],
  ['SpineAct', 'S'],
  ['Dr. Rao Physio', 'RP'],
  ['  आरोग्य केंद्र ', 'आक'],
  ['', '?'],
])('%s -> %s', (name, expected) => {
  expect(initials(name)).toBe(expected);
});
