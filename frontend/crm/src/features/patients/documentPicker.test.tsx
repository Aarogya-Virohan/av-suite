import React, { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { dictionary } from '../../lib/i18n';
import '../../lib/i18n/test-support';
import { DocumentPicker, type PendingDocument } from './components/NewPatientDocuments';

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

const en = dictionary('en');
const hi = dictionary('hi');
const categories = (t: typeof en) => (Object.keys(t.categories) as (keyof typeof t.categories)[]).map((value) => ({ value, label: t.categories[value] }));

function Harness({ t = en, maxFiles }: { t?: typeof en; maxFiles?: number }) {
  const [docs, setDocs] = useState<PendingDocument[]>([]);
  return <DocumentPicker value={docs} onChange={setDocs} categories={categories(t)} maxFiles={maxFiles} copy={t.documents} forPatient />;
}

const file = (name: string, type = 'image/png') => new File([new Uint8Array([1, 2, 3])], name, { type });
const pick = (...files: File[]) => fireEvent.change(screen.getByLabelText(en.documents.add), { target: { files } });

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:x');
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('adding documents one at a time, as a phone does', () => {
  it('keeps the first files when the picker is opened again, each with its own type', () => {
    render(<Harness />);
    pick(file('a.png'));
    pick(file('b.png'));
    pick(file('c.pdf', 'application/pdf'));
    const selects = screen.getAllByRole('combobox');
    expect(selects).toHaveLength(3);
    fireEvent.change(selects[0], { target: { value: 'x_ray_scan' } });
    fireEvent.change(selects[1], { target: { value: 'lab_result' } });
    expect((screen.getAllByRole('combobox') as HTMLSelectElement[]).map((s) => s.value)).toEqual(['x_ray_scan', 'lab_result', 'medical_report']);
  });

  it('shows a button to add another document once one is added, and it opens the picker', () => {
    render(<Harness />);
    expect(screen.queryByRole('button', { name: en.documents.addAnother })).toBeNull();
    pick(file('a.png'));
    const button = screen.getByRole('button', { name: en.documents.addAnother });
    const opened = vi.spyOn(screen.getByLabelText(en.documents.add) as HTMLInputElement, 'click');
    fireEvent.click(button);
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it('has a plain button for the first document too', () => {
    render(<Harness />);
    expect(screen.getByRole('button', { name: en.documents.add })).toBeTruthy();
  });

  it('says so when the limit is reached, instead of silently locking the control', () => {
    render(<Harness maxFiles={2} />);
    pick(file('a.png'), file('b.png'));
    expect(screen.getByText(en.documents.tooMany(2))).toBeTruthy();
    expect((screen.getByRole('button', { name: en.documents.addAnother }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('has the same wording in Hindi', () => {
    expect(hi.documents.addAnother.length).toBeGreaterThan(0);
    expect(hi.documents.addAnother).not.toBe(en.documents.addAnother);
  });
});
