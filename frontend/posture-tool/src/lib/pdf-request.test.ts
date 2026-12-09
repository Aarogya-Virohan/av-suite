import { describe, expect, it } from 'vitest';
import { pdfRequestBody } from './pdf-request';
import type { PostureReport } from '@/types/posture';

const view = (photoUrl?: string) => ({ measurements: [], photoUrl }) as unknown;

function report(photos: Record<string, string | undefined>): PostureReport {
  return {
    reportId: 'PT-20261210-ABCD1234',
    patient: { name: 'Asha Rao', age: 34, caseRef: 'S1-000007', assessmentDate: '', clinician: '' },
    views: { front: view(photos.front), side: view(photos.side), back: view(photos.back) },
  } as unknown as PostureReport;
}

describe('pdfRequestBody', () => {
  it('sends the photographs of a new report with its id', () => {
    const body = pdfRequestBody(report({ front: 'data:image/jpeg;base64,F', side: 'data:image/jpeg;base64,S', back: 'data:image/jpeg;base64,B' }));
    expect(body).toEqual({
      reportId: 'PT-20261210-ABCD1234',
      photos: { front: 'data:image/jpeg;base64,F', side: 'data:image/jpeg;base64,S', back: 'data:image/jpeg;base64,B' },
    });
  });

  it('leaves out a view whose photograph is empty or missing', () => {
    const body = pdfRequestBody(report({ front: '', side: 'data:image/jpeg;base64,S' }));
    expect(body.photos).toEqual({ side: 'data:image/jpeg;base64,S' });
  });

  it('sends only the id for a saved report, which has no photographs', () => {
    const body = pdfRequestBody(report({}));
    expect(body).toEqual({ reportId: 'PT-20261210-ABCD1234' });
    expect('photos' in body).toBe(false);
  });

  it('sends nothing else from the report', () => {
    const body = pdfRequestBody(report({ front: 'data:image/jpeg;base64,F' }));
    expect(Object.keys(body).sort()).toEqual(['photos', 'reportId']);
  });
});
