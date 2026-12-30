import { expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

import type { PostureReport } from '@/types/posture';
import ReportCard from './ReportCard';

const view = { measurements: [], photoUrl: '', interpretation: '', captureSource: 'camera' };
const report = {
  reportId: 'PT-1',
  patient: { name: 'Asha Rao', age: 34, gender: 'Female', caseRef: 'ASC-000007', assessmentDate: '2026-12-30', clinician: 'Dr Test' },
  views: { side: view, front: view, back: view },
  synthesis: { hypertonic: [], inhibited: [] },
} as unknown as PostureReport;

// D-044 (RR-6): the PDF is called "Posture Screening Report".
it('has one title, the one of the PDF', () => {
  const html = renderToStaticMarkup(<ReportCard data={report} />);
  expect(html.match(/<h1/g)).toHaveLength(1);
  expect(html).toContain('>Posture Screening Report</h1>');
  expect(html).not.toMatch(/posture assessment report/i);
});
