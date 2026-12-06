import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { AddPatientSlideOver } from './components/AddPatientSlideOver';
import { DocumentsTab } from './components/DocumentsTab';

vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn() }, apiErrorCode: vi.fn(), API_BASE_URL: '' }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('./components/PatientFormFields', () => ({ PatientFormFields: () => null }));
vi.mock('../../lib/schemas', async (load) => {
  const real = await load<typeof import('../../lib/schemas')>();
  const { z } = await import('zod');
  return { ...real, patientFormSchema: z.any(), toPatientPayload: (v: unknown) => v };
});

const get = vi.mocked(apiClient.get);
const post = vi.mocked(apiClient.post);
const original = useAuthStore.getState();

const wrap = (node: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>{node}</QueryClientProvider>);

beforeEach(() => {
  useAuthStore.setState({ role: 'front_desk' as never, capabilities: { 'documents.view': 'all', 'documents.upload': 'all' } as never });
  URL.createObjectURL = vi.fn(() => 'blob:x');
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useAuthStore.setState({ role: original.role, capabilities: original.capabilities });
});

describe('Documents tab for the front desk', () => {
  it('a clinical document shows date and uploader only, with no open or download', async () => {
    get.mockResolvedValue({ data: { items: [
      { id: 'd1', restricted: true, can_open: false, can_remove: false, label: 'Clinical document', created_at: '2026-12-06T05:00:00Z', uploaded_by_name: 'Asha Verma' },
      { id: 'd2', restricted: false, can_open: true, can_remove: true, label: 'Aadhaar', category: 'id_proof', file_type: 'application/pdf', file_size: 2048, created_at: '2026-12-06T05:00:00Z', uploaded_by_name: 'Ravi Kumar' },
    ] } } as never);
    wrap(<DocumentsTab patientId="p1" />);
    expect(await screen.findByText('Clinical document · 6 Dec 2026 · uploaded by Asha Verma')).toBeTruthy();
    expect(screen.getAllByRole('button', { name: /^View / })).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: /^Download / })).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: /^Remove / })).toHaveLength(1);
  });
});

describe('add patient with documents', () => {
  it('keeps the patient when an upload fails and offers Retry', async () => {
    let uploads = 0;
    post.mockImplementation(async (url: string) => {
      if (url === '/patients') return { data: { data: { id: 'p9' } } } as never;
      uploads += 1;
      if (uploads === 1) throw new Error('Storage is not reachable.');
      return { data: { id: 'd' } } as never;
    });
    const onClose = vi.fn();
    wrap(<AddPatientSlideOver isOpen onClose={onClose} />);
    const files = [new File(['a'], 'report.pdf', { type: 'application/pdf' }), new File(['b'], 'id.png', { type: 'image/png' })];
    fireEvent.change(screen.getByLabelText('Add documents'), { target: { files } });
    expect(screen.getByTitle('Preview of report.pdf')).toBeTruthy();
    expect(screen.getByAltText('Preview of id.png')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Save Patient' }));
    const retry = await screen.findByRole('button', { name: 'Retry' });
    await waitFor(() => expect(uploads).toBe(2));
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.click(retry);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(post.mock.calls.filter(([url]) => url === '/patients')).toHaveLength(1);
    expect(post.mock.calls.filter(([url]) => url === '/patients/p9/documents')).toHaveLength(3);
  });
});
