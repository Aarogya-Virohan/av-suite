import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

import PreviousReports, { PreviousReportsView, loadPreviousReports, type PreviousReportsState } from './PreviousReports';
import type { SavedReportListing } from '@/lib/api';

const listing = (reportId: string): SavedReportListing => ({
  reportId,
  createdAt: '2026-12-09T10:00:00Z',
  assessmentDate: '2026-12-09',
  clinician: 'Dr Mehta',
  analysisVersion: null,
});

const noop = () => {};
const view = (state: PreviousReportsState) =>
  renderToStaticMarkup(<PreviousReportsView state={state} onOpen={noop} onRetry={noop} busyId={null} />);

describe('Earlier posture reports section', () => {
  it('is on screen while loading, not hidden', () => {
    // First paint of the component itself, before any data has come back.
    const html = renderToStaticMarkup(<PreviousReports patientId="p1" version={0} onOpen={noop} busyId={null} />);
    expect(html).toContain('Earlier posture reports');
    expect(html).toContain('Loading earlier reports…');
  });

  it('says so when the patient has no earlier reports', () => {
    const html = view({ status: 'ready', reports: [] });
    expect(html).toContain('Earlier posture reports');
    expect(html).toContain('No earlier posture reports for this patient yet.');
  });

  it('says so and offers Try again when loading failed', () => {
    const html = view({ status: 'failed' });
    expect(html).toContain('Earlier posture reports');
    expect(html).toContain('Could not load earlier reports.');
    expect(html).toContain('Try again');
  });

  it('lists the reports with an Open button each', () => {
    const html = view({ status: 'ready', reports: [listing('PT-1'), listing('PT-2')] });
    expect(html).toContain('PT-1');
    expect(html).toContain('PT-2');
    expect(html.match(/data-testid="open-report"/g)).toHaveLength(2);
    expect(html).not.toContain('No earlier posture reports');
  });

  it('keeps calm, plain copy: no raw errors or alarming words', () => {
    const states: PreviousReportsState[] = [{ status: 'loading' }, { status: 'failed' }, { status: 'ready', reports: [] }];
    for (const state of states) {
      expect(view(state)).not.toMatch(/risky|danger|warning|fatal|denied|expired|error|undefined|null/i);
    }
  });
});

describe('loadPreviousReports', () => {
  it('asks for the reports of the patient it was given and returns only those', async () => {
    const list = vi.fn(async (id: string) => (id === 'p1' ? [listing('PT-A')] : [listing('PT-B')]));
    const state = await loadPreviousReports('p1', list);
    expect(list).toHaveBeenCalledWith('p1');
    expect(state).toEqual({ status: 'ready', reports: [listing('PT-A')] });
  });

  it('is ready with an empty list when there are none', async () => {
    expect(await loadPreviousReports('p1', async () => [])).toEqual({ status: 'ready', reports: [] });
  });

  it('is failed when the request fails', async () => {
    const list = vi.fn(async () => {
      throw new Error('network');
    });
    expect(await loadPreviousReports('p1', list)).toEqual({ status: 'failed' });
  });
});
