import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { afterEach, describe, expect, it, vi } from 'vitest';

// The clinician on a report is the clinic's doctor from CRM Settings, set by
// the server. The intake form has no Clinician box and sends nothing for it.

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');

describe('intake form', () => {
  it('has no Clinician box and no clinician state', () => {
    const page = read('../app/page.tsx');
    expect(page).not.toMatch(/label="Clinician"/);
    expect(page).not.toMatch(/clinicianName|setClinicianName/);
  });
});

describe('generateReport', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('does not send clinician_name', async () => {
    let sent: FormData | undefined;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).startsWith('data:')) return new Response(new Blob(['x'], { type: 'image/jpeg' }));
        sent = init?.body as FormData;
        return new Response(JSON.stringify({ reportId: 'PT-1' }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }),
    );
    const { generateReport } = await import('@/lib/api');
    const view = { displayImage: 'data:image/jpeg;base64,AA==' };
    await generateReport({
      detection: { detectionToken: 'tok', views: { front: view, side: view, back: view } },
      review: { confirmed: true },
      patientId: 'p1',
      patientHeightCm: '172',
      frontSource: 'camera',
      sideSource: 'camera',
      backSource: 'camera',
      frontLevel: null,
      sideLevel: null,
      backLevel: null,
    } as never);
    expect(sent).toBeInstanceOf(FormData);
    expect(sent!.has('clinician_name')).toBe(false);
    expect(sent!.get('patient_id')).toBe('p1');
    expect(sent!.get('patient_height_cm')).toBe('172');
  });
});
