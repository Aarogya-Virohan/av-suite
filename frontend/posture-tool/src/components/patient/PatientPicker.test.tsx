import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

import PatientPicker from './PatientPicker';

const html = (code?: string | null) => renderToStaticMarkup(<PatientPicker onSelect={() => {}} clinicCode={code} />);

// LIVE-D15: never the code of another clinic.
describe('example under the patient search', () => {
  it('uses the code of this clinic', () => {
    expect(html('asc ')).toContain('for example ASC-000123');
  });
  it.each([undefined, null, '', '  '])('shows no example when the code is %j', (code) => {
    expect(html(code)).not.toMatch(/000123|SPC/);
  });
});
